"""Knowledge-base ingestion.

Run from the backend folder:

    python -m app.ingest            # rebuild only documents whose PDF changed
    python -m app.ingest --force    # rebuild everything
    python -m app.ingest --check    # verify the saved knowledge base, change nothing

Pipeline per PDF:
  1. validate (reject corrupted / scanned / empty files loudly)
  2. clean each page (page numbers, "IndiaCode" footers, amendment footnotes)
  3. split into Sections / Articles using each Act's heading style
  4. verify against the Act's own table of contents (nothing silently lost)
  5. write deterministic chunk ids so re-running never creates duplicates
"""
from __future__ import annotations

import argparse
import bisect
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from .config import BASE_DIR
from .pdf_validation import OK, ValidationReport, sha256_of, validate_pdf

PARSER_VERSION = "5"
SCHEMA_VERSION = 1
MIN_TOC_COVERAGE = 0.97
TARGET_CHUNK_CHARS = 2000
HARD_CHUNK_CHARS = 3200

DASHES = "—–⎯―"

# --------------------------------------------------------------------------- #
# Page cleaning
# --------------------------------------------------------------------------- #
_PAGE_NUM = re.compile(r"^(\d{1,3}|\([ivxlc]{1,7}\)|[ivxlc]{1,7})$")
_FOOTNOTE_START = re.compile(
    r"^\d{1,3}\.\s+(Subs\.|Ins\.|Added\s+by|Omitted\b|Rep\.|Re-?numbered|"
    r"The\s+(words|word|figures|brackets|letters?|expression|entries|entry|Explanation|proviso|sub-|"
    r"marginal|heading)|(Sub-)?[Cc]lause\s*\(|Paragraph\s*[\d(]|Sub-section\s*\(|Proviso\b|In\s+exercise\s+of)"
)
_FOOTNOTE_NUM = re.compile(r"^(\d{1,3})\.\s+")


def clean_page(raw: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Return (body_lines, footnotes[(marker, text)]) for one page."""
    raw = re.sub(r"[\ue000-\uf8ff\u200b\u200c\u200d\ufeff]", "", raw)  # icon-font asterisks, zero-width chars
    lines = [ln.rstrip() for ln in raw.replace("\r", "").split("\n")]
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in lines]
    lines = [ln for ln in lines if ln and ln.lower() != "indiacode"]
    if lines and _PAGE_NUM.match(lines[0]):
        lines = lines[1:]

    # Amendment footnotes sit at the bottom of a page. Split them off so they
    # do not pollute the statutory text.
    cut = None
    for i, ln in enumerate(lines):
        if i >= max(3, int(len(lines) * 0.25)) and _FOOTNOTE_START.match(ln):
            cut = i
            break
    if cut is None:
        return lines, []
    body, foot_lines = lines[:cut], lines[cut:]
    notes: list[tuple[str, str]] = []
    for ln in foot_lines:
        m = _FOOTNOTE_NUM.match(ln)
        if m and _FOOTNOTE_START.match(ln):
            notes.append((m.group(1), ln))
        elif notes:
            notes[-1] = (notes[-1][0], notes[-1][1] + " " + ln)
    return body, notes


# --------------------------------------------------------------------------- #
# Heading detection
# --------------------------------------------------------------------------- #
HEAD = re.compile(
    # optional amendment marker glued to the number:  "2[21A."  "3*[239A."  "[259."
    r"(?m)^[ \t]*(?:\d{1,2}\*?\[|\*\[)?\[?(?P<num>\d{1,3}[A-Z]{0,2})\.[ \t]*[" + DASHES + r"]?[ \t]*"
    # title may start with a footnote marker ("6[Penalty ...") and may wrap over lines
    r"(?P<title>(?:\d{1,2}\[)?[A-Z“\"\[(‘'](?:(?!\n[ \t]*\d{1,3}[A-Z]{0,2}\.[ \t])[^" + DASHES + r"]){1,300}?)"
    # the period before the dash is sometimes missing or follows a closing bracket
    r"[ \t]*\.?[ \t]*\]?[ \t]*\.?[ \t]*[" + DASHES + r"]+"
)
CHAPTER = re.compile(
    r"(?m)^[ \t]*(?P<kind>CHAPTER|PART)[ \t]+(?P<num>[IVXLCDM]+[A-Z]?|\d+[A-Z]?)\b[ \t.]*[" + DASHES + r"-]*[ \t]*(?P<rest>.*)$"
)
_ORD = r"(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH)"
SCHEDULE = re.compile(
    r"(?m)^[ \t]*(?:\d{1,2}\[)?(?:THE[ \t]+(?:" + _ORD + r"[ \t]+)?SCHEDULES?|" + _ORD + r"[ \t]+SCHEDULE"
    r"|APPENDIX[ \t]+[IVX]+)[ \t]*$"
)
TOC_LINE = re.compile(r"^\[?(?P<num>\d{1,3}[A-Z]{0,2})\.\s+(?P<rest>\S.*)$")


def _num_key(num: str) -> tuple[int, str]:
    m = re.match(r"(\d+)([A-Z]*)$", num)
    return int(m.group(1)), m.group(2)


def _accept(prev: tuple[int, str] | None, cand: tuple[int, str]) -> bool:
    """A heading is real only if it follows the running section sequence."""
    if prev is None:
        return cand == (1, "")
    pn, ps = prev
    cn, cs = cand
    if cn == pn:
        return cs > ps
    return pn < cn <= pn + 40


def _norm_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip()
    title = re.sub(r"(?<=[A-Za-z]) -(?=[A-Za-z])", "-", title)
    title = re.sub(r"\d{1,2}\[", "", title)          # drop glued footnote markers
    title = title.replace("]", "").lstrip("[").strip()
    title = re.sub(r"\d{0,2}\*+", " ", title)            # "2***" = omitted text in the source
    title = re.sub(r"\s+", " ", title).strip()
    title = re.sub(r"\s+([.,;:])", r"\1", title)
    return title.rstrip(" .")


_PARA_START = re.compile(
    r"^(\([A-Za-z0-9]{1,6}\)|\d{1,3}[A-Z]{0,2}\.\s|Illustrations?\b|Explanations?\b|Provided\b|"
    r"Exceptions?\b|Note\b|Comment\b|\*)"
)


def reflow(text: str) -> str:
    """Join wrapped lines into paragraphs, keeping clause starts on their own line."""
    paras: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if paras and not _PARA_START.match(line):
            paras[-1] += " " + line
        else:
            paras.append(line)
    out = "\n".join(paras)
    out = re.sub(r"\s+([.,;:)])", r"\1", out)
    out = re.sub(r"(?<=[A-Za-z]) -(?=[A-Za-z])", "-", out)   # PDF artefact: "non -cognizable" -> "non-cognizable"
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


def split_text(text: str) -> list[str]:
    """Split long text on paragraph boundaries into ~TARGET_CHUNK_CHARS parts."""
    paras: list[str] = []
    for p in text.split("\n"):
        if len(p) > HARD_CHUNK_CHARS:
            pieces = re.split(r"(?<=[.;:])\s+", p)
            buf = ""
            for piece in pieces:
                if buf and len(buf) + len(piece) > TARGET_CHUNK_CHARS:
                    paras.append(buf)
                    buf = piece
                else:
                    buf = f"{buf} {piece}".strip()
            if buf:
                paras.append(buf)
        else:
            paras.append(p)
    parts: list[str] = []
    cur: list[str] = []
    size = 0
    for p in paras:
        if cur and size + len(p) > TARGET_CHUNK_CHARS:
            parts.append("\n".join(cur))
            cur, size = [], 0
        cur.append(p)
        size += len(p) + 1
    if cur:
        parts.append("\n".join(cur))
    return parts or [""]


# --------------------------------------------------------------------------- #
# Document parsing
# --------------------------------------------------------------------------- #
class ParsedDoc:
    def __init__(self) -> None:
        self.sections: list[dict] = []
        self.schedules: list[dict] = []
        self.toc_expected: set[str] = set()
        self.toc_omitted: set[str] = set()
        self.body_start_page = 0
        self.preamble: dict | None = None
        self.as_on: str | None = None


def _find_body_start(cleaned: list[tuple[list[str], list]]) -> int:
    """Index of the first page holding real "1. Title.—" text (not the table of contents)."""
    for idx, (lines, _) in enumerate(cleaned):
        if idx < 2:
            continue
        for m in HEAD.finditer("\n".join(lines)):
            if m.group("num") == "1":
                return idx
    raise ValueError("Could not locate the start of the statutory text (section/article 1).")


def _parse_toc(cleaned: list[tuple[list[str], list]], body_start: int) -> tuple[set[str], set[str]]:
    expected: set[str] = set()
    omitted: set[str] = set()
    for lines, _ in cleaned[2:body_start]:
        joined: list[str] = []
        for ln in lines:
            if TOC_LINE.match(ln):
                joined.append(ln)
            elif joined and not re.match(r"^(CHAPTER|PART|SECTIONS|ARTICLES|Contents|THE )", ln):
                joined[-1] += " " + ln
        for entry in joined:
            m = TOC_LINE.match(entry)
            num = m.group("num")
            if re.search(r"Omitted|Repealed|\bRep\.", m.group("rest")) or entry.startswith("["):
                omitted.add(num)
            else:
                expected.add(num)
    return expected - omitted, omitted


def parse_document(pages: list[str]) -> ParsedDoc:
    doc = ParsedDoc()
    cleaned = [clean_page(p) for p in pages]
    body_start = _find_body_start(cleaned)
    doc.body_start_page = body_start + 1
    m_on = re.search(r"As on (?:the )?([^\]\[]{4,40})\]", " ".join(pages[0].split()), re.I) if pages else None
    doc.as_on = m_on.group(1).strip() if m_on else None
    doc.toc_expected, doc.toc_omitted = _parse_toc(cleaned, body_start)

    # one text for the whole body, with a page index per character offset
    chunks_text: list[str] = []
    page_starts: list[int] = []
    page_numbers: list[int] = []
    offset = 0
    for idx in range(body_start, len(cleaned)):
        page_text = "\n".join(cleaned[idx][0]) + "\n"
        page_starts.append(offset)
        page_numbers.append(idx + 1)
        chunks_text.append(page_text)
        offset += len(page_text)
    text = "".join(chunks_text)

    def page_at(pos: int) -> int:
        return page_numbers[max(0, bisect.bisect_right(page_starts, pos) - 1)]

    # --- find section headings, accepting only those that follow the sequence
    heads: list[dict] = []
    prev: tuple[int, str] | None = None
    pos = 0
    while True:
        m = HEAD.search(text, pos)
        if not m:
            break
        num = m.group("num")
        key = _num_key(num)
        if not _accept(prev, key):
            # a footnote digit can be glued to the number ("266A" really is "66A")
            alt = num[1:] if len(re.match(r"\d+", num).group()) >= 3 else None
            if alt and _accept(prev, _num_key(alt)):
                num, key = alt, _num_key(alt)
            else:
                pos = m.start() + 1
                continue
        heads.append({"num": num, "title": _norm_title(m.group("title")), "start": m.start(), "body": m.end()})
        prev = key
        pos = m.end()

    if not heads:
        raise ValueError("No sections were detected.")

    # --- preamble / long title ("An Act to ...") - the real answer to "what is the purpose of this Act?"
    pre_text = text[: heads[0]["start"]]
    pm = re.search(r"(?m)^[ \t]*(?:ACT NO\.|An Act to\b)", pre_text)
    if pm:
        doc.preamble = {
            "text": reflow(re.sub(r"(?m)^[ \t]*(?:PART|CHAPTER)\b.*$", "", pre_text[pm.start():])),
            "page_start": page_at(pm.start()), "page_end": page_at(max(pm.start(), heads[0]["start"] - 1)),
        }
    else:  # the Constitution's preamble sits on the page before Article 1
        for idx in range(2, body_start + 1):
            joined = "\n".join(cleaned[idx][0])
            wm = re.search(r"WE,\s+THE\s+PEOPLE\s+OF\s+INDIA.*?GIVE\s+TO\s+OURSELVES\s+THIS\s+CONSTITUTION\.?", joined, re.S)
            if wm:
                doc.preamble = {"text": reflow(wm.group(0)), "page_start": idx + 1, "page_end": idx + 1}
                break

    # --- where do schedules begin (after the last section heading)?
    sched_m = None
    for sm in SCHEDULE.finditer(text, heads[-1]["body"]):
        sched_m = sm
        break
    body_end = sched_m.start() if sched_m else len(text)

    # --- chapter / part markers (only before the schedules)
    markers: list[dict] = []
    for cm in CHAPTER.finditer(text, 0, body_end):
        after = text[cm.end():body_end].split("\n")
        rest = cm.group("rest").strip()
        title_lines = [rest] if rest else []
        end = cm.end()
        consumed = 0
        for ln in after[1:3] if after and after[0] == "" else after[:2]:
            s = ln.strip()
            if s and s == s.upper() and sum(c.isalpha() for c in s) >= 3 and not rest and not CHAPTER.match(s):
                title_lines.append(s)
                consumed += len(ln) + 1
            else:
                break
        end += consumed + (1 if consumed else 0)
        markers.append({
            "start": cm.start(), "end": min(end, body_end),
            "kind": cm.group("kind").title(), "num": cm.group("num"),
            "title": re.sub(r"\s+", " ", re.sub(r"\d{1,2}\[|\]", "", " ".join(title_lines))).strip().title(),
        })

    def strip_markers(seg_start: int, seg_end: int) -> str:
        seg = text[seg_start:seg_end]
        for mk in sorted((x for x in markers if seg_start <= x["start"] < seg_end), key=lambda x: -x["start"]):
            seg = seg[: mk["start"] - seg_start] + seg[min(mk["end"], seg_end) - seg_start:]
        return seg

    def context_at(pos_: int) -> dict:
        ctx: dict[str, str] = {}
        for mk in markers:
            if mk["start"] > pos_:
                break
            label = f"{mk['kind']} {mk['num']}" + (f" - {mk['title']}" if mk["title"] else "")
            if mk["kind"] == "Part":
                ctx["part"] = label
                ctx.pop("chapter", None)  # a new Part restarts chapter numbering
            else:
                ctx["chapter"] = label
        return ctx

    # --- footnotes: attach each to the section on that page that carries its marker
    sect_bounds = [(h["start"], heads[i + 1]["start"] if i + 1 < len(heads) else body_end) for i, h in enumerate(heads)]
    notes_for: dict[int, list[str]] = {i: [] for i in range(len(heads))}
    for pi, idx in enumerate(range(body_start, len(cleaned))):
        foot = cleaned[idx][1]
        if not foot:
            continue
        p_start = page_starts[pi]
        p_end = page_starts[pi + 1] if pi + 1 < len(page_starts) else len(text)
        overlapping = [i for i, (s, e) in enumerate(sect_bounds) if s < p_end and e > p_start]
        for marker, note_text in foot:
            target = None
            for i in overlapping:
                s, e = sect_bounds[i]
                seg = text[max(s, p_start):min(e, p_end)]
                if re.search(rf"(?<!\d){marker}\[", seg):
                    target = i
                    break
            if target is None and overlapping:
                target = overlapping[0]
            if target is not None:
                notes_for[target].append(note_text)

    for i, h in enumerate(heads):
        s, e = sect_bounds[i]
        raw = strip_markers(h["body"], e)
        ctx = context_at(h["start"])
        doc.sections.append({
            "number": h["num"], "title": h["title"],
            "text": reflow(raw),
            "page_start": page_at(h["start"]),
            "page_end": page_at(max(h["start"], e - 1)),
            "chapter": ctx.get("chapter"), "part": ctx.get("part"),
            "notes": " ".join(notes_for[i])[:1500],
        })

    # --- schedules / appendices (kept as their own chunks, never merged into a section)
    if sched_m:
        tail = text[sched_m.start():]
        marks = list(SCHEDULE.finditer(tail))
        for j, sm in enumerate(marks):
            seg_end = marks[j + 1].start() if j + 1 < len(marks) else len(tail)
            raw_name = re.sub(r"\s+", " ", re.sub(r"^\s*\d{1,2}\[", "", sm.group(0))).strip()
            name = ("Appendix " + raw_name.split()[-1]) if raw_name.startswith("APPENDIX") else raw_name.title().removeprefix("The ")
            seg_text = reflow(tail[sm.end():seg_end])
            doc.schedules.append({
                "name": name, "text": seg_text,
                "page_start": page_at(sched_m.start() + sm.start()),
                "page_end": page_at(sched_m.start() + max(sm.start(), seg_end - 1)),
            })
    return doc


# --------------------------------------------------------------------------- #
# Chunk building
# --------------------------------------------------------------------------- #
def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _base(cfg: dict, sha: str) -> dict:
    return {
        "doc_id": cfg["doc_id"], "act": cfg["act"], "act_short": cfg["short"],
        "source_file": cfg["file"], "source_url": cfg.get("source_url"), "pdf_sha256": sha,
        "chapter": None, "part": None, "notes": "",
    }


def build_chunks(cfg: dict, parsed: ParsedDoc, sha: str) -> list[dict]:
    chunks: list[dict] = []
    base = _base(cfg, sha)

    if parsed.preamble and parsed.preamble["text"]:
        pre = parsed.preamble
        for pi, part in enumerate(split_text(pre["text"])):
            chunks.append({**base, "id": f"{cfg['doc_id']}:preamble:{pi + 1}", "unit": "Preamble",
                           "number": "Preamble", "title": f"Preamble and long title of the {cfg['act']} (purpose of the Act)",
                           "page_start": pre["page_start"], "page_end": pre["page_end"],
                           "part_index": pi + 1, "parts_total": 1, "text": part, "kind": "preamble"})

    # Outline chunks: the list of section titles inside each Part / Chapter. They let the search
    # answer overview questions ("what are the fundamental rights?") that no single section answers.
    groups: dict[str, list[dict]] = {}
    for sec in parsed.sections:
        label = " / ".join(x for x in (sec["part"], sec["chapter"]) if x)
        if label:
            groups.setdefault(label, []).append(sec)
    for label, secs in groups.items():
        if len(secs) < 2:
            continue
        unit = cfg["unit"].lower() + "s"
        lines = [f"{label} ({secs[0]['number']} to {secs[-1]['number']}, {len(secs)} {unit}):"]
        lines += [f"{x['number']}. {x['title']}." for x in secs]
        parts = split_text("\n".join(lines))
        for pi, part in enumerate(parts):
            chunks.append({**base, "id": f"{cfg['doc_id']}:outline-{_slug(label)}:{pi + 1}", "unit": "Outline",
                           "number": label, "title": f"Contents of {label}",
                           "page_start": min(x["page_start"] for x in secs), "page_end": max(x["page_end"] for x in secs),
                           "part_index": pi + 1, "parts_total": len(parts), "text": part, "kind": "outline",
                           "members": [x["number"] for x in secs]})
    for sec in parsed.sections:
        parts = split_text(sec["text"])
        for pi, part in enumerate(parts):
            chunks.append({
                "id": f"{cfg['doc_id']}:{_slug(cfg['unit'])}-{sec['number']}:{pi + 1}",
                "doc_id": cfg["doc_id"], "act": cfg["act"], "act_short": cfg["short"],
                "unit": cfg["unit"], "number": sec["number"], "title": sec["title"],
                "chapter": sec["chapter"], "part": sec["part"],
                "page_start": sec["page_start"], "page_end": sec["page_end"],
                "part_index": pi + 1, "parts_total": len(parts),
                "text": part, "notes": sec["notes"] if pi == 0 else "",
                "source_file": cfg["file"], "source_url": cfg.get("source_url"),
                "pdf_sha256": sha, "kind": "section",
            })
    for si, sch in enumerate(parsed.schedules):
        parts = split_text(sch["text"])
        for pi, part in enumerate(parts):
            chunks.append({
                "id": f"{cfg['doc_id']}:schedule-{si + 1}-{_slug(sch['name'])}:{pi + 1}",
                "doc_id": cfg["doc_id"], "act": cfg["act"], "act_short": cfg["short"],
                "unit": "Schedule", "number": sch["name"], "title": sch["name"],
                "chapter": None, "part": None,
                "page_start": sch["page_start"], "page_end": sch["page_end"],
                "part_index": pi + 1, "parts_total": len(parts),
                "text": part, "notes": "",
                "source_file": cfg["file"], "source_url": cfg.get("source_url"),
                "pdf_sha256": sha, "kind": "schedule",
            })
    return chunks


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def load_registry(data_dir: Path) -> list[dict]:
    reg = json.loads((data_dir / "documents.json").read_text(encoding="utf-8"))["documents"]
    ids = [d["doc_id"] for d in reg]
    if len(set(ids)) != len(ids):
        raise ValueError("documents.json has duplicate doc_id values.")
    return reg


def process_document(cfg: dict, data_dir: Path) -> tuple[dict, list[dict]]:
    path = data_dir / cfg["file"]
    report, pages = validate_pdf(path)
    entry = {
        "doc_id": cfg["doc_id"], "file": cfg["file"], "act": cfg["act"], "short": cfg["short"],
        "unit": cfg["unit"], "parser_version": PARSER_VERSION, "validation": report.to_dict(),
        "status": report.status, "message": report.message, "sha256": report.sha256,
        "pages": report.pages, "chunks": 0, "units_parsed": 0, "schedule_chunks": 0, "as_on": None,
        "toc_expected": 0, "toc_matched": 0, "toc_coverage": 0.0, "toc_missing": [],
        "warnings": list(report.warnings),
    }
    if not report.ok:
        return entry, []
    try:
        parsed = parse_document(pages)
    except Exception as exc:
        entry["status"] = "parse_error"
        entry["message"] = f"Text was readable but could not be split into sections: {exc}"
        return entry, []

    chunks = build_chunks(cfg, parsed, report.sha256)
    got = {s["number"] for s in parsed.sections}
    missing = sorted(parsed.toc_expected - got, key=lambda n: (_num_key(n)))
    matched = len(parsed.toc_expected & got)
    coverage = matched / len(parsed.toc_expected) if parsed.toc_expected else 0.0
    entry.update({
        "chunks": len(chunks), "units_parsed": len(parsed.sections),
        "schedule_chunks": sum(1 for c in chunks if c["kind"] == "schedule"),
        "toc_expected": len(parsed.toc_expected), "toc_matched": matched,
        "toc_coverage": round(coverage, 4), "toc_missing": missing[:60], "as_on": parsed.as_on,
        "body_start_page": parsed.body_start_page,
    })
    if coverage < MIN_TOC_COVERAGE:
        entry["status"] = "incomplete"
        entry["message"] = (
            f"Only {matched}/{len(parsed.toc_expected)} table-of-contents entries were found "
            f"({coverage:.1%}); missing e.g. {missing[:10]}."
        )
    else:
        entry["message"] = (
            f"Parsed {len(parsed.sections)} {cfg['unit'].lower()}s into {len(chunks)} chunks; "
            f"{coverage:.1%} of the table of contents verified."
        )
    return entry, chunks


def read_kb(kb_dir: Path) -> tuple[dict | None, list[dict]]:
    mf, cf = kb_dir / "manifest.json", kb_dir / "chunks.jsonl"
    if not mf.exists() or not cf.exists():
        return None, []
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    chunks = [json.loads(line) for line in cf.read_text(encoding="utf-8").splitlines() if line.strip()]
    return manifest, chunks


def ingest(data_dir: Path, kb_dir: Path, force: bool = False, log=print) -> dict:
    registry = load_registry(data_dir)
    registered = {d["file"] for d in registry}
    unregistered = sorted(p.name for p in data_dir.glob("*.pdf") if p.name not in registered)
    if unregistered:
        raise ValueError(
            f"PDF(s) in {data_dir} not listed in documents.json: {unregistered}. "
            "Add them to the registry (they are never skipped silently)."
        )

    old_manifest, old_chunks = read_kb(kb_dir)
    old_docs = {d["doc_id"]: d for d in (old_manifest or {}).get("documents", [])}
    by_doc: dict[str, list[dict]] = {}
    for c in old_chunks:
        by_doc.setdefault(c["doc_id"], []).append(c)

    entries: list[dict] = []
    all_chunks: list[dict] = []
    for cfg in registry:
        path = data_dir / cfg["file"]
        old = old_docs.get(cfg["doc_id"])
        reuse = (
            not force and old and path.exists() and old.get("status") == OK
            and old.get("sha256") == sha256_of(path) and old.get("parser_version") == PARSER_VERSION
            and old.get("act") == cfg["act"] and old.get("short") == cfg["short"]
            and by_doc.get(cfg["doc_id"])
        )
        if reuse:
            log(f"[unchanged] {cfg['file']}: reusing {len(by_doc[cfg['doc_id']])} chunks")
            entries.append(old)
            all_chunks.extend(by_doc[cfg["doc_id"]])
            continue
        entry, chunks = process_document(cfg, data_dir)
        log(f"[{entry['status']:>10}] {cfg['file']}: {entry['message']}")
        entries.append(entry)
        all_chunks.extend(chunks)

    ids = [c["id"] for c in all_chunks]
    dupes = {i for i in ids if ids.count(i) > 1} if len(ids) != len(set(ids)) else set()
    if dupes:
        raise ValueError(f"Duplicate chunk ids produced: {sorted(dupes)[:5]}")

    manifest = {
        "schema_version": SCHEMA_VERSION, "parser_version": PARSER_VERSION,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_chunks": len(all_chunks), "documents": entries,
    }
    kb_dir.mkdir(parents=True, exist_ok=True)
    (kb_dir / "chunks.jsonl").write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in all_chunks) + "\n", encoding="utf-8"
    )
    (kb_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def check(data_dir: Path, kb_dir: Path, log=print) -> bool:
    """Verify the saved KB matches the PDFs and every document is healthy."""
    manifest, chunks = read_kb(kb_dir)
    if not manifest:
        log("FAIL: knowledge base files not found. Run: python -m app.ingest")
        return False
    good = True
    docs = {d["doc_id"]: d for d in manifest["documents"]}
    for cfg in load_registry(data_dir):
        d = docs.get(cfg["doc_id"])
        if not d:
            log(f"FAIL {cfg['file']}: missing from manifest"); good = False; continue
        if d["status"] != OK:
            log(f"FAIL {cfg['file']}: {d['status']} - {d['message']}"); good = False; continue
        if d["sha256"] != sha256_of(data_dir / cfg["file"]):
            log(f"FAIL {cfg['file']}: PDF changed since last ingest; re-run ingestion."); good = False; continue
        log(f"ok   {cfg['file']}: {d['chunks']} chunks, TOC coverage {d['toc_coverage']:.1%}")
    ids = [c["id"] for c in chunks]
    if len(ids) != len(set(ids)):
        log("FAIL: duplicate chunk ids"); good = False
    return good


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the Nyaya AI legal knowledge base.")
    ap.add_argument("--force", action="store_true", help="re-process every PDF")
    ap.add_argument("--check", action="store_true", help="verify the saved knowledge base only")
    args = ap.parse_args(argv)
    data_dir, kb_dir = BASE_DIR / "data", BASE_DIR / "knowledge_base"
    if args.check:
        return 0 if check(data_dir, kb_dir) else 1
    try:
        manifest = ingest(data_dir, kb_dir, force=args.force)
    except Exception as exc:
        print(f"INGESTION FAILED: {exc}", file=sys.stderr)
        return 1
    bad = [d for d in manifest["documents"] if d["status"] != OK]
    print(f"\nTotal chunks: {manifest['total_chunks']}")
    if bad:
        print("Documents with problems:", file=sys.stderr)
        for d in bad:
            print(f"  - {d['file']}: {d['status']} - {d['message']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
