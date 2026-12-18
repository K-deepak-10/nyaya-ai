"""Clean model output and check it against the retrieved sources."""
from __future__ import annotations

import html
import re

_FENCE = re.compile(r"(```.*?```)", re.S)
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_ESCAPED = re.compile(r"\\([*_#|\[\]()>~`.!+-])")
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad]")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_answer(text: str) -> str:
    """Fix the malformed Markdown seen in the first version of the app.

    The old UI showed literal ``&#x20;``, ``\\*\\*bold\\*\\*`` and raw tables. We repair
    that here, at the source, instead of only patching it in the browser.
    Code blocks are left untouched.
    """
    if not text:
        return ""
    text = _THINK.sub("", text)
    parts = _FENCE.split(text)
    for i, part in enumerate(parts):
        if part.startswith("```"):
            continue
        part = html.unescape(part)               # &#x20; &amp; &nbsp; ...
        part = part.replace("\u00a0", " ")
        part = _ESCAPED.sub(r"\1", part)         # \*\*bold\*\* -> **bold**
        part = _ZERO_WIDTH.sub("", part)
        part = _CTRL.sub("", part)
        part = re.sub(r"<\s*br\s*/?>", "\n", part, flags=re.I)
        part = re.sub(r"<[^>\n]{1,80}>", "", part)  # drop any stray HTML tags
        parts[i] = part
    out = "".join(parts)
    out = re.sub(r"[ \t]+\n", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


_CITE = re.compile(r"\[S(\d{1,2})\]")


def clean_citations(answer: str, n_sources: int) -> tuple[str, list[int]]:
    """Remove [S#] markers that point at a source that does not exist; return cited ids."""
    cited: list[int] = []

    def fix(m: re.Match) -> str:
        k = int(m.group(1))
        if 1 <= k <= n_sources:
            if k not in cited:
                cited.append(k)
            return m.group(0)
        return ""

    return _CITE.sub(fix, answer), sorted(cited)


_REF = re.compile(r"\b(Section|Sec\.|Article|Art\.)\s*(\d{1,3}[A-Z]{0,2})\b")


def verify_references(answer: str, chunks: list[dict]) -> list[str]:
    """List Section/Article numbers the answer mentions that are NOT in the retrieved sources.

    This is a safety net against invented citations: anything returned here is shown
    to the user as "not found in the retrieved sources - verify before relying on it".
    """
    known: dict[str, set[str]] = {"section": set(), "article": set()}
    for c in chunks:
        unit = c["unit"].lower()
        if unit in known:
            known[unit].add(c["number"].upper())
        for m in c.get("members") or []:
            known["article" if c["doc_id"] == "constitution" else "section"].add(str(m).upper())
    missing: list[str] = []
    for m in _REF.finditer(answer):
        kind = "section" if m.group(1).lower().startswith("sec") else "article"
        num = m.group(2).upper()
        if num not in known[kind]:
            label = f"{'Section' if kind == 'section' else 'Article'} {num}"
            if label not in missing:
                missing.append(label)
    return missing


_EMERGENCY = re.compile(
    r"\b(suicid\w*|kill (myself|me)|end my life|being (beaten|attacked|abused|stalked|followed)|"
    r"domestic (violence|abuse)|kidnap\w*|trafficking|child abuse|molest\w*|raped|acid attack|"
    r"threaten\w* (to kill|me)|in danger|beating me|hitting me|abusing me)\b", re.I)


def looks_urgent(text: str) -> bool:
    return bool(_EMERGENCY.search(text))
