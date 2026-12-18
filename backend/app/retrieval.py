"""Search over the legal knowledge base.

Why BM25 and not embeddings?  Legal questions lean on exact words ("cognizable",
"Article 21", "arrest"). BM25 is free, needs no model download (important on
Render's small free instance), is fast, and is easy to explain. Embeddings can be
added later if measurements show BM25 missing relevant passages.

What this module adds on top of plain BM25:
  * explicit lookups: "section 173 BNSS", "Article 21"
  * a small, readable thesaurus (FIR -> "information in cognizable cases", ...)
  * soft boosts when the question names an Act or an obvious topic
  * a relevance gate: it reports "strong", "weak" or "none" so the answer
    generator never pretends to be grounded when nothing relevant was found
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

K1 = 1.4
B = 0.75
ACT_BOOST = 1.5
TOPIC_BOOST = 1.25

STOPWORDS = frozenset("""
a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having
he her here hers him his how i if in into is it its itself just me more most my no nor not now of off on
once only or other our out over own same she should so some such than that the their them then there these
they this those through to too under until up very was we were what when where which while who whom why
will with would you your yours tell explain please give say mean means meaning want need know indian india
law legal act section sections provision provisions under says defined define described like
""".split())
# note: "act", "section", "law", "india" are removed because they appear in nearly every chunk.

# ---- readable thesaurus: trigger regex -> extra search words (weight 0.5) ---------------------
EXPANSIONS: list[tuple[str, str]] = [
    (r"\bfir\b|first information report", "information cognizable offence police station orally reduced writing signed informant"),
    (r"\bpurpose\b|\bobjectives?\b|object of|aim of|why was .* (enacted|passed|made)", "preamble long title enacted consolidate provide principles"),
    (r"\bipc\b|indian penal code", "repeal savings Indian Penal Code"),
    (r"\bcrpc\b|\bcr\.?p\.?c\b|code of criminal procedure", "repeal savings Code of Criminal Procedure"),
    (r"indian evidence act|\bevidence act\b", "repeal savings Indian Evidence Act"),
    (r"\bbail\b", "bail bond released surety cognizable non-bailable"),
    (r"arrested person|rights? of (an? )?(arrest|accused|detain)\w*|when (i|you|someone) (am|are|is) arrested", "arrest informed grounds relative friend Magistrate twenty-four hours"),
    (r"without (a )?warrant|warrantless", "police officer arrest without warrant cognizable offence"),
    (r"self[- ]incrimination|right to (remain )?silent|right to silence|compelled to be a witness", "accused of any offence compelled to be a witness against himself"),
    (r"cyber ?crime|hacking|hacker|identity theft|phishing", "computer resource penalty offences hacking identity theft cheating personation cyber terrorism"),
    (r"\bonline fraud|\bonline scam|\bupi fraud", "cheating by personation computer resource dishonestly"),
    (r"refund|money back", "defect deficiency complaint refund replace price paid unfair trade practice District Commission"),
    (r"e-?commerce|online shopping|online seller|marketplace", "e-commerce electronic service provider unfair trade practice product seller"),
    (r"consumer complaint|file a complaint.*consumer|consumer court|consumer forum", "complaint District Commission manner in which complaint shall be made"),
    (r"defective product|faulty product|warranty", "defect product liability manufacturer seller deficiency"),
    (r"fundamental rights?", "fundamental rights equality freedom exploitation religion cultural educational remedies Part III"),
    (r"directive principles?", "directive principles of State policy Part IV"),
    (r"fundamental dut(y|ies)", "fundamental duties citizen Part IVA"),
    (r"right to equality", "equality before law discrimination public employment untouchability titles"),
    (r"right to (life|liberty|privacy)", "protection of life and personal liberty procedure established by law"),
    (r"freedom of speech|free speech", "freedom of speech and expression reasonable restrictions"),
    (r"evidence|admissib", "relevant fact proof admissible evidence"),
    (r"electronic (record|evidence)|digital evidence", "electronic record electronic or digital record admissibility certificate"),
    (r"confession", "confession police officer Magistrate relevancy"),
    (r"witness", "witness examination oath testimony"),
    (r"\btheft\b|stealing", "theft dishonestly movable property"),
    (r"\bdefamation\b", "defamation imputation reputation"),
    (r"women|woman|sexual harassment|rape|molest", "woman sexual offences outrage modesty"),
    (r"summons|warrant", "summons warrant of arrest appear Court"),
    (r"charge ?sheet|police report", "police report investigation final report Magistrate"),
    (r"civil (case|suit|matter)|criminal (case|matter)|civil and criminal|civil vs|civil versus", "civil proceedings criminal proceedings offence trial Magistrate Court complaint compensation"),
    (r"\bzero fir\b", "irrespective of the area where the offence is committed police station"),
    (r"limitation|time limit", "period of limitation cognizance"),
    (r"legal aid|free lawyer", "legal aid defend lawyer engaged"),
    (r"digital signature", "digital signature electronic signature certifying authority subscriber"),
    (r"data protection|personal data|privacy", "sensitive personal data compensation failure to protect data disclosure of information"),
    (r"obscen|porn|child sexual", "obscene electronic form sexually explicit publishing transmitting"),
]
_EXPANSIONS = [(re.compile(p, re.I), words) for p, words in EXPANSIONS]

# ---- soft topic -> Act hints -----------------------------------------------------------
TOPIC_HINTS: list[tuple[str, str]] = [
    (r"fundamental right|constitution|\barticle\b|directive principle|preamble|president|parliament|governor|supreme court|high court|writ|citizenship|untouchab", "constitution"),
    (r"consumer|refund|e-?commerce|defective|deficien|product liability|unfair trade|misleading advertis|district commission|warranty|seller", "cpa"),
    (r"cyber|hacking|computer|electronic record|digital signature|data breach|identity theft|phishing|intermediar|online|social media|internet", "it_act"),
    (r"evidence|witness|admissib|confession|burden of proof|presumption|testimony|expert opinion|relevancy|sakshya", "bsa"),
    (r"\bfir\b|first information|arrest|bail|police|investigat|trial|magistrate|summons|warrant|charge ?sheet|cognizable|bnss|nagarik|procedure|remand|custody|complaint to magistrate", "bnss"),
    (r"murder|theft|robbery|rape|cheating|defamation|kidnap|punishment for|culpable|hurt|assault|dacoity|extortion|sedition|bns\b|nyaya sanhita|offence of", "bns"),
]
_TOPIC_HINTS = [(re.compile(p, re.I), doc) for p, doc in TOPIC_HINTS]

# ---- well-known laws that are NOT in the knowledge base --------------------------------
# The app must say so by name instead of improvising. Extend this list as needed.
NOT_IN_KB: list[tuple[str, str]] = [
    (r"hindu marriage|hindu succession|special marriage act|divorce|alimony|maintenance of wife|dowry prohibition|muslim personal|guardians and wards", "family / personal laws (e.g. Hindu Marriage Act)"),
    (r"income[- ]tax|\bitr\b|\bgst\b|goods and services tax rate|customs act|tds\b", "tax laws (Income-tax Act, GST Acts)"),
    (r"right to information|\brti\b", "Right to Information Act, 2005"),
    (r"motor vehicles? act|challan|traffic (fine|rule|violation)|driving licen[cs]e|red light|helmet", "Motor Vehicles Act, 1988"),
    (r"\bpassport", "Passports Act, 1967"),
    (r"stamp duty|registration act|property regist|transfer of property|\brera\b|real estate|tenan|rent control|eviction|land acquisition", "property / registration / tenancy laws"),
    (r"labou?r (code|law)|industrial disputes|minimum wages?|\bepf\b|gratuity|maternity benefit|posh act|sexual harassment at (the )?workplace|termination of employment|wrongful termination", "labour and employment laws"),
    (r"companies act|\bllp\b|insolvency|\bibc\b|sebi|arbitration|negotiable instruments?|cheque bounce|section 138", "company / commercial laws (Companies Act, Negotiable Instruments Act, ...)"),
    (r"contract act|specific relief|code of civil procedure|\bcpc\b|limitation act", "civil-law statutes (Contract Act, CPC, Limitation Act)"),
    (r"pocso|juvenile justice|ndps|narcotic|domestic violence|protection of women from|dowry death|498a", "special criminal statutes (POCSO, NDPS, Domestic Violence Act, ...)"),
    (r"copyright|patent|trademark|trade mark", "intellectual-property laws"),
    (r"citizenship act|immigration|foreigners act|visa", "citizenship / immigration laws"),
]
_NOT_IN_KB = [(re.compile(p, re.I), name) for p, name in NOT_IN_KB]

_REF_SECTION = re.compile(r"\b(?:sections?|sec\.?|s\.)\s*(\d{1,3}[A-Za-z]{0,2})\b", re.I)
_REF_ARTICLE = re.compile(r"\b(?:articles?|art\.?)\s*(\d{1,3}[A-Za-z]{0,2})\b", re.I)


def stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("ing"):
        return w[:-3]
    if len(w) > 4 and w.endswith("ed"):
        return w[:-2]
    if len(w) > 5 and w.endswith(("sses", "shes", "ches", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def tokenize(text: str, drop_stopwords: bool = True) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if drop_stopwords and (w in STOPWORDS or len(w) < 2):
            continue
        out.append(stem(w))
    return out


def has_non_latin_text(text: str) -> bool:
    """True when the message is mostly in a non-Latin script (e.g. Tamil)."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    non_ascii = sum(1 for c in letters if ord(c) > 0x024F)
    return non_ascii / len(letters) > 0.4


@dataclass
class Passage:
    chunk: dict
    score: float
    coverage: float = 0.0
    match: str = "bm25"  # "reference" for explicit Section/Article lookups

    @property
    def label(self) -> str:
        c = self.chunk
        pages = f"{c['page_start']}" if c["page_start"] == c["page_end"] else f"{c['page_start']}-{c['page_end']}"
        part = f", part {c['part_index']}/{c['parts_total']}" if c["parts_total"] > 1 else ""
        if c["unit"] == "Preamble":
            unit = "Preamble"
        elif c["unit"] == "Outline":
            unit = f"{c['number']} (list of provisions)"
        elif c["unit"] == "Schedule":
            unit = c["number"]
        else:
            unit = f"{c['unit']} {c['number']}"
        return f"{c['act_short']}, {unit} - {c['title']} (PDF p. {pages}{part})"


@dataclass
class SearchResult:
    status: str  # "strong" | "weak" | "none"
    passages: list[Passage] = field(default_factory=list)
    query_terms: list[str] = field(default_factory=list)
    explicit_refs: list[str] = field(default_factory=list)
    legacy_acts: list[str] = field(default_factory=list)
    unavailable_laws: list[str] = field(default_factory=list)
    best_coverage: float = 0.0
    best_score: float = 0.0


class KnowledgeBase:
    def __init__(self, chunks: list[dict], manifest: dict | None):
        self.manifest = manifest or {}
        self.chunks = chunks
        self.docs = {d["doc_id"]: d for d in self.manifest.get("documents", [])}
        self._alias_to_doc: list[tuple[str, str]] = []
        self._postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self._doc_len: list[int] = []
        self._tokens: list[set[str]] = []
        self._by_ref: dict[tuple[str, str], list[int]] = defaultdict(list)
        self._build()

    # ---- construction -----------------------------------------------------------------
    @classmethod
    def load(cls, kb_dir: Path, registry: list[dict] | None = None) -> "KnowledgeBase":
        mf, cf = Path(kb_dir) / "manifest.json", Path(kb_dir) / "chunks.jsonl"
        if not mf.exists() or not cf.exists():
            return cls([], None)
        manifest = json.loads(mf.read_text(encoding="utf-8"))
        chunks = [json.loads(x) for x in cf.read_text(encoding="utf-8").splitlines() if x.strip()]
        kb = cls(chunks, manifest)
        if registry:
            kb.set_aliases(registry)
        return kb

    def set_aliases(self, registry: list[dict]) -> None:
        pairs = []
        for d in registry:
            for a in [d["short"], d["act"], *d.get("aliases", [])]:
                pairs.append((a.lower(), d["doc_id"]))
        self._alias_to_doc = sorted(set(pairs), key=lambda p: -len(p[0]))

    def _build(self) -> None:
        for i, c in enumerate(self.chunks):
            toks = tokenize(c["title"]) * 3 + tokenize(c["text"])
            if c.get("chapter"):
                toks += tokenize(c["chapter"])
            self._doc_len.append(len(toks))
            self._tokens.append(set(toks))
            for term, tf in Counter(toks).items():
                self._postings[term].append((i, tf))
            self._by_ref[(c["unit"].lower(), c["number"].upper())].append(i)
        self._avgdl = (sum(self._doc_len) / len(self._doc_len)) if self._doc_len else 1.0
        n = len(self.chunks)
        self._idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self._postings.items()}
        self._max_idf = max(self._idf.values(), default=1.0)

    # ---- state ------------------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return bool(self.chunks) and all(d.get("status") == "ok" for d in self.manifest.get("documents", []))

    def summary(self) -> dict:
        docs = [{
            "doc_id": d["doc_id"], "act": d["act"], "short": d["short"], "file": d["file"],
            "status": d["status"], "message": d["message"], "pages": d.get("pages", 0),
            "units": d.get("units_parsed", 0), "chunks": d.get("chunks", 0),
            "toc_coverage": d.get("toc_coverage", 0.0), "sha256": (d.get("sha256") or "")[:12],
        } for d in self.manifest.get("documents", [])]
        return {
            "ready": self.ready, "total_chunks": len(self.chunks),
            "built_at": self.manifest.get("built_at"), "documents": docs,
        }

    # ---- query analysis ---------------------------------------------------------------
    def _mentioned_docs(self, q: str) -> set[str]:
        found = set()
        for alias, doc in self._alias_to_doc:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", q):
                found.add(doc)
        return found

    def _topic_docs(self, q: str) -> set[str]:
        return {doc for rx, doc in _TOPIC_HINTS if rx.search(q)}

    def _explicit(self, q: str, named: set[str]) -> tuple[list[int], list[str]]:
        hits: list[int] = []
        refs: list[str] = []
        for m in _REF_SECTION.finditer(q):
            num = m.group(1).upper()
            refs.append(f"Section {num}")
            for idx in self._by_ref.get(("section", num), []):
                if not named or self.chunks[idx]["doc_id"] in named:
                    hits.append(idx)
        for m in _REF_ARTICLE.finditer(q):
            num = m.group(1).upper()
            refs.append(f"Article {num}")
            hits.extend(self._by_ref.get(("article", num), []))
        return hits, refs

    # ---- search -----------------------------------------------------------------------
    def search(self, query: str, top_k: int = 5) -> SearchResult:
        q = query.lower()
        base_terms = tokenize(q)
        weights: dict[str, float] = {t: 1.0 for t in base_terms}

        # Words explained by a thesaurus rule or by a named Act ("FIR", "BNS") are not
        # statute vocabulary, so they must not count as "missing" in the coverage test.
        explained: set[str] = set()
        for rx, words in _EXPANSIONS:
            m = rx.search(q)
            if m:
                explained.update(tokenize(m.group(0)))
                for t in tokenize(words):
                    weights.setdefault(t, 0.5)
        named = self._mentioned_docs(q)
        for alias, doc in self._alias_to_doc:
            if doc in named and re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", q):
                explained.update(tokenize(alias))
        topical = self._topic_docs(q)
        legacy = [a for a in ("ipc", "crpc", "indian evidence act") if re.search(rf"\b{a}\b", q)]
        unavailable = [name for rx, name in _NOT_IN_KB if rx.search(q)]
        ref_hits, refs = self._explicit(q, named)

        result = SearchResult(status="none", query_terms=base_terms, explicit_refs=refs,
                              legacy_acts=legacy, unavailable_laws=unavailable)
        if not self.chunks:
            return result

        scores: dict[int, float] = defaultdict(float)
        for term, w in weights.items():
            postings = self._postings.get(term)
            if not postings:
                continue
            idf = self._idf[term]
            for idx, tf in postings:
                norm = tf + K1 * (1 - B + B * self._doc_len[idx] / self._avgdl)
                scores[idx] += w * idf * (tf * (K1 + 1)) / norm

        for idx in list(scores):
            doc = self.chunks[idx]["doc_id"]
            if doc in named:
                scores[idx] *= ACT_BOOST
            elif doc in topical:
                scores[idx] *= TOPIC_BOOST

        # coverage = share of the question's informative words (by rarity) found in the passage.
        # Unknown words count against it: if the user asks about something the corpus has never
        # heard of, that is evidence the corpus cannot answer.
        needed: dict[str, float] = {}
        for t, w in weights.items():
            if w == 1.0 and t in explained:
                continue
            if w == 1.0:
                needed[t] = self._idf.get(t, self._max_idf)
            elif t in self._idf:
                needed[t] = 0.5 * self._idf[t]
        denom = sum(needed.values())

        def coverage(idx: int) -> float:
            if denom <= 0:
                return 0.0
            return sum(v for t, v in needed.items() if t in self._tokens[idx]) / denom

        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[: top_k * 4]
        passages: list[Passage] = []
        seen: set[int] = set()
        per_section: Counter = Counter()
        for idx in dict.fromkeys(ref_hits):
            passages.append(Passage(self.chunks[idx], score=999.0, coverage=1.0, match="reference"))
            seen.add(idx)
            per_section[(self.chunks[idx]["doc_id"], self.chunks[idx]["number"])] += 1
        for idx, sc in ranked:
            if idx in seen:
                continue
            c = self.chunks[idx]
            key = (c["doc_id"], c["number"])
            if per_section[key] >= 2:
                continue
            per_section[key] += 1
            passages.append(Passage(c, score=sc, coverage=coverage(idx)))
            seen.add(idx)

        n_ref = len([p for p in passages if p.match == "reference"])
        passages = passages[: max(top_k, n_ref)]
        if not passages:
            return result

        if n_ref:
            result.status, result.best_coverage, result.best_score = "strong", 1.0, 999.0
            result.passages = passages
            return result

        # strength comes from the best passage among the top three by score
        top_score = passages[0].score
        best = max(passages[:3], key=lambda p: p.coverage * (p.score / top_score))
        result.best_coverage, result.best_score = best.coverage, best.score
        if best.coverage >= STRONG_COVERAGE and best.score >= STRONG_SCORE:
            status = "strong"
        elif best.coverage >= WEAK_COVERAGE and best.score >= WEAK_SCORE:
            status = "weak"
        else:
            status = "none"
        if status == "none" and named and passages[0].chunk["doc_id"] in named and not unavailable:
            status = "weak"  # the user named an Act we hold and its own text ranks first
        if unavailable:  # the question is about a law we do not hold: never claim strong support
            status = "weak" if status == "strong" else "none"
        result.status = status
        result.passages = passages if status != "none" else []
        return result


# Calibrated thresholds (see tests/test_retrieval.py and the README "Tuning retrieval").
STRONG_COVERAGE = 0.70
STRONG_SCORE = 12.0
WEAK_COVERAGE = 0.40
WEAK_SCORE = 6.0
