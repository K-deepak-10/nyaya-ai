"""Nyaya AI backend (FastAPI).

React -> /api/chat -> retrieve passages (BM25) -> Groq -> sanitised answer + sources
"""
from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import Settings
from .ingest import load_registry
from .llm import GroqLLM, LLMClient, LLMError, LLMNotConfigured
from .postprocess import clean_citations, looks_urgent, sanitize_answer, verify_references
from .prompts import REWRITE_SYSTEM, build_system_prompt, format_sources
from .resources import DISCLAIMER, HELPLINES, LINKS
from .retrieval import KnowledgeBase, has_non_latin_text, tokenize

log = logging.getLogger("nyaya")

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HISTORY_TURNS_SENT_TO_MODEL = 8


# ----------------------------------------------------------------------------- models
class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[HistoryItem] = []
    language: Literal["en", "ta"] = "en"


class SearchRequest(BaseModel):
    query: str


# ----------------------------------------------------------------------------- helpers
class RateLimiter:
    """Small in-memory sliding-window limiter (per client IP). Enough for one Render instance."""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(self._hits) > 5000:  # bound memory
            for k in [k for k, v in self._hits.items() if not v]:
                del self._hits[k]
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def _bad(status: int, code: str, detail: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": detail})


def _clean_text(value: str) -> str:
    return _CONTROL.sub("", value).strip()


_FOLLOWUP = re.compile(
    r"^(and|also|then|so|what about|how about|why|how|who|when|where)\b|\b(it|its|that|this|they|them|their|those|these|he|she|his|her)\b",
    re.I,
)


def build_retrieval_query(message: str, history: list[HistoryItem]) -> str:
    """Follow-ups ("and who can file it?") borrow the previous user question for searching.

    A message is treated as a follow-up only if it is short AND refers back to something
    (pronoun / "and..." / "what about..."), or has almost no content words of its own.
    A complete standalone question is searched as written.
    """
    n = len(tokenize(message))
    is_followup = n < 2 or (n < 6 and bool(_FOLLOWUP.search(message)))
    if not is_followup:
        return message
    for item in reversed(history):
        if item.role == "user":
            return f"{item.content} {message}"
    return message


def source_payload(i: int, passage, as_on: dict[str, str | None], cited: bool) -> dict:
    c = passage.chunk
    return {
        "id": f"S{i}", "cited": cited, "match": passage.match, "label": passage.label,
        "act": c["act"], "act_short": c["act_short"], "kind": c["kind"],
        "unit": c["unit"], "number": c["number"], "title": c["title"],
        "chapter": c.get("chapter"), "part": c.get("part"),
        "page_start": c["page_start"], "page_end": c["page_end"],
        "part_index": c["part_index"], "parts_total": c["parts_total"],
        "text": c["text"], "notes": (c.get("notes") or "")[:600],
        "source_file": c["source_file"], "source_url": c.get("source_url"),
        "as_on": as_on.get(c["doc_id"]),
        "score": None if passage.match == "reference" else round(passage.score, 2),
    }


# ----------------------------------------------------------------------------- app factory
def create_app(settings: Settings | None = None, llm: LLMClient | None = None, kb: KnowledgeBase | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if kb is None:
        kb = KnowledgeBase.load(settings.kb_dir, load_registry(settings.data_dir))
    if llm is None and settings.groq_api_key:
        llm = GroqLLM(settings.groq_api_key, settings.groq_model, settings.llm_timeout_seconds)

    as_on = {d["doc_id"]: d.get("as_on") for d in kb.manifest.get("documents", [])}
    chat_limiter = RateLimiter(settings.chat_rate_limit_per_minute)
    search_limiter = RateLimiter(max(30, settings.chat_rate_limit_per_minute * 2))
    ai_cache: dict = {"at": 0.0, "value": None}

    app = FastAPI(title="Nyaya AI API", version="2.0.0", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.settings, app.state.kb, app.state.llm = settings, kb, llm

    app.add_middleware(
        CORSMiddleware, allow_origins=list(settings.allowed_origins), allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type"], max_age=600,
    )

    @app.middleware("http")
    async def limit_body_size(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_body_bytes:
            return JSONResponse(status_code=413, content={"detail": {"code": "too_large", "message": "Request is too large."}})
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(_: Request, __: RequestValidationError):
        # never echo the offending input back
        return JSONResponse(status_code=422, content={"detail": {"code": "invalid_request", "message": "The request format is invalid."}})

    @app.exception_handler(Exception)
    async def on_unhandled(_: Request, exc: Exception):
        log.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": {"code": "internal_error", "message": "Something went wrong on the server."}})

    def client_ip(request: Request) -> str:
        if settings.trust_proxy:
            fwd = request.headers.get("x-forwarded-for", "")
            if fwd:
                return fwd.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def ai_status() -> dict:
        if llm is None:
            return {"configured": False, "reachable": None, "model": None, "detail": "GROQ_API_KEY is not set."}
        now = time.monotonic()
        if ai_cache["value"] is None or now - ai_cache["at"] > 60:
            ok, detail = llm.ping()
            ai_cache.update(at=now, value=(ok, detail))
        ok, detail = ai_cache["value"]
        return {"configured": True, "reachable": ok, "model": getattr(llm, "model", None), "detail": detail}

    # ------------------------------------------------------------------ routes
    @app.get("/api/healthz")
    def healthz():
        """Cheap liveness probe for Render (does not call external services)."""
        return {"status": "ok"}

    @app.get("/api/health")
    def health():
        kbs = kb.summary()
        ai = ai_status()
        if not kbs["ready"]:
            status = "unavailable"
        elif ai["configured"] and ai["reachable"]:
            status = "ok"
        else:
            status = "degraded"
        return {"status": status, "knowledge_base": {k: v for k, v in kbs.items() if k != "documents"}, "ai_service": ai, "environment": settings.app_env}

    @app.get("/api/sources")
    def sources():
        s = kb.summary()
        for d in s["documents"]:
            d["as_on"] = as_on.get(d["doc_id"])
        return s

    @app.get("/api/resources")
    def resources():
        return {"helplines": HELPLINES, "links": LINKS, "disclaimer": DISCLAIMER}

    @app.post("/api/search")
    def search(req: SearchRequest, request: Request):
        if not search_limiter.allow(client_ip(request)):
            raise _bad(429, "rate_limited", "Too many requests. Please wait a minute.")
        q = _clean_text(req.query)
        if not q:
            raise _bad(400, "empty_query", "Please enter a search query.")
        if len(q) > 500:
            raise _bad(400, "query_too_long", "Search query is too long (max 500 characters).")
        if not kb.ready:
            raise _bad(503, "kb_unavailable", "The legal knowledge base is not available.")
        res = kb.search(q, settings.top_k)
        return {"status": res.status, "sources": [source_payload(i, p, as_on, False) for i, p in enumerate(res.passages, 1)]}

    @app.post("/api/chat")
    def chat(req: ChatRequest, request: Request):
        started = time.monotonic()
        if not chat_limiter.allow(client_ip(request)):
            raise _bad(429, "rate_limited", "You are sending messages too quickly. Please wait a minute.")

        message = _clean_text(req.message)
        if not message:
            raise _bad(400, "empty_message", "Please type a question.")
        if len(message) > settings.max_message_chars:
            raise _bad(400, "message_too_long", f"Your message is too long (max {settings.max_message_chars} characters).")
        if len(req.history) > settings.max_history_items:
            raise _bad(400, "history_too_long", f"Conversation history is too long (max {settings.max_history_items} messages).")
        history: list[HistoryItem] = []
        for item in req.history:
            content = _clean_text(item.content)
            if len(content) > settings.max_history_item_chars:
                raise _bad(400, "history_item_too_long", "A message in the conversation history is too long.")
            if content:
                history.append(HistoryItem(role=item.role, content=content))

        if not kb.ready:
            raise _bad(503, "kb_unavailable", "The legal knowledge base is not available, so answers cannot be sourced. Please contact the administrator.")
        if llm is None:
            raise _bad(503, LLMNotConfigured.code, LLMNotConfigured.public_message)

        try:
            search_query = message
            if has_non_latin_text(message):
                # statutes are in English: let the model turn the question into an English search query
                search_query = _clean_text(llm.complete(
                    [{"role": "system", "content": REWRITE_SYSTEM}, {"role": "user", "content": message}], 80))[:300] or message
            search_query = build_retrieval_query(search_query, history)
            result = kb.search(search_query, settings.top_k)

            system = build_system_prompt(req.language, result.status, result.unavailable_laws, result.legacy_acts)
            user_block = f"{format_sources(result.passages, as_on)}\n\nQUESTION:\n{message}"
            messages = [{"role": "system", "content": system}]
            messages += [{"role": h.role, "content": h.content[:1500]} for h in history[-HISTORY_TURNS_SENT_TO_MODEL:]]
            messages.append({"role": "user", "content": user_block})
            raw = llm.complete(messages, settings.llm_max_tokens)
        except LLMError as exc:
            log.warning("chat failed: %s", exc.code)
            raise _bad(exc.http_status, exc.code, exc.public_message) from None

        answer = sanitize_answer(raw)
        answer, cited = clean_citations(answer, len(result.passages))
        unverified = verify_references(answer, [p.chunk for p in result.passages])
        urgent = looks_urgent(message)
        log.info("chat ok status=%s passages=%d cited=%d unverified=%d lang=%s ms=%d",
                 result.status, len(result.passages), len(cited), len(unverified), req.language, (time.monotonic() - started) * 1000)

        return {
            "answer": answer,
            "language": req.language,
            "retrieval": {
                "status": result.status,
                "explicit_references": result.explicit_refs,
                "unavailable_laws": result.unavailable_laws,
                "search_query": search_query if search_query != message else None,
            },
            "sources": [source_payload(i, p, as_on, i in cited) for i, p in enumerate(result.passages, 1)],
            "unverified_references": unverified,
            "emergency": {"helplines": [h for h in HELPLINES if h["id"] in ("emergency", "women", "child", "mental_health", "cyber")]} if urgent else None,
            "disclaimer": DISCLAIMER[req.language],
            "model": getattr(llm, "model", None),
        }

    return app


def get_app() -> FastAPI:
    """Factory for `uvicorn app.main:get_app --factory`."""
    return create_app()
