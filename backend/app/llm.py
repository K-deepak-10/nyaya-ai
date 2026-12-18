"""Thin wrapper around the Groq SDK so the rest of the app never touches provider details."""
from __future__ import annotations

import logging
from typing import Protocol

log = logging.getLogger("nyaya.llm")


class LLMError(Exception):
    """Base class. Messages are safe to log but are never shown to users verbatim."""
    code = "llm_error"
    http_status = 502
    public_message = "The AI service returned an error. Please try again."


class LLMNotConfigured(LLMError):
    code, http_status = "llm_not_configured", 503
    public_message = "The AI service is not configured on the server."


class LLMMisconfigured(LLMError):
    code, http_status = "llm_misconfigured", 503
    public_message = "The AI service rejected the server's credentials or model name."


class LLMBusy(LLMError):
    code, http_status = "llm_busy", 429
    public_message = "The AI service is busy right now. Please try again in a minute."


class LLMUnavailable(LLMError):
    code, http_status = "llm_unavailable", 503
    public_message = "The AI service is temporarily unreachable. Please try again."


class LLMClient(Protocol):
    def complete(self, messages: list[dict], max_tokens: int) -> str: ...

    def ping(self) -> tuple[bool, str]: ...


class GroqLLM:
    def __init__(self, api_key: str, model: str, timeout: int = 45):
        from groq import Groq  # imported lazily so tests run without the key

        self.model = model
        self._client = Groq(api_key=api_key, timeout=timeout, max_retries=1)

    def _translate(self, exc: Exception) -> LLMError:
        import groq

        if isinstance(exc, (groq.AuthenticationError, groq.PermissionDeniedError, groq.NotFoundError, groq.BadRequestError)):
            return LLMMisconfigured(type(exc).__name__)
        if isinstance(exc, groq.RateLimitError):
            return LLMBusy(type(exc).__name__)
        if isinstance(exc, (groq.APIConnectionError, groq.APITimeoutError)):
            return LLMUnavailable(type(exc).__name__)
        return LLMError(type(exc).__name__)

    def complete(self, messages: list[dict], max_tokens: int) -> str:
        extra: dict = {}
        if self.model.startswith("openai/gpt-oss"):
            extra["reasoning_effort"] = "low"  # reasoning tokens count against max_completion_tokens
        try:
            resp = self._client.chat.completions.create(
                model=self.model, messages=messages, temperature=0.2,
                max_completion_tokens=max_tokens, **extra,
            )
        except Exception as exc:  # translated; provider text is never passed on to users
            err = self._translate(exc)
            log.warning("groq call failed: %s", type(exc).__name__)
            raise err from None
        text = (resp.choices[0].message.content or "").strip() if resp.choices else ""
        if not text:
            raise LLMError("empty completion")
        return text

    def ping(self) -> tuple[bool, str]:
        """Reachable? Credentials accepted? Does the configured model exist?"""
        try:
            listing = self._client.with_options(timeout=4, max_retries=0).models.list()
        except Exception as exc:
            return False, self._translate(exc).code
        ids = {getattr(m, "id", None) for m in getattr(listing, "data", []) or []}
        if ids and self.model not in ids:
            return False, "model_not_found"
        return True, "reachable"
