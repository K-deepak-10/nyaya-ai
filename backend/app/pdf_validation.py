"""Validate a legal PDF *before* it is processed.

The original project's PDF looked fine but was corrupted (every compressed
stream destroyed by a text-mode copy), so retrieval silently returned
nothing. This module makes that failure loud and specific.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pypdf import PdfReader

REPLACEMENT_BYTES = b"\xef\xbf\xbd"  # UTF-8 for U+FFFD, the signature of text-mode corruption
MIN_TEXT_PAGE_RATIO = 0.90
MIN_AVG_CHARS_PER_PAGE = 300
MIN_PAGE_TEXT_CHARS = 50
MAX_PDF_BYTES = 60 * 1024 * 1024

# status values
OK = "ok"
CORRUPTED = "corrupted"
SCANNED = "scanned_needs_ocr"
EMPTY = "empty"
ERROR = "error"


@dataclass
class ValidationReport:
    file: str
    status: str = ERROR
    message: str = ""
    sha256: str = ""
    size_bytes: int = 0
    pages: int = 0
    text_pages: int = 0
    total_chars: int = 0
    replacement_chars: int = 0
    image_objects: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == OK

    def to_dict(self) -> dict:
        return asdict(self)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def extract_pages(path: Path) -> list[str]:
    """Extract raw text for every page (empty string if a page fails)."""
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    reader = PdfReader(str(path), strict=False)
    out: list[str] = []
    for page in reader.pages:
        try:
            out.append(page.extract_text() or "")
        except Exception:  # a single bad page must not hide the rest
            out.append("")
    return out


def validate_pdf(path: Path) -> tuple[ValidationReport, list[str]]:
    """Return (report, page_texts). page_texts is empty unless status is ok."""
    report = ValidationReport(file=path.name)
    if not path.exists():
        report.message = "File not found."
        return report, []
    report.size_bytes = path.stat().st_size
    if report.size_bytes == 0:
        report.status, report.message = EMPTY, "File is empty (0 bytes)."
        return report, []
    if report.size_bytes > MAX_PDF_BYTES:
        report.message = f"File is larger than the {MAX_PDF_BYTES // (1024 * 1024)} MB limit."
        return report, []

    raw = path.read_bytes()
    report.sha256 = hashlib.sha256(raw).hexdigest()
    if not raw.startswith(b"%PDF-"):
        report.message = "Not a PDF file (missing %PDF- header)."
        return report, []

    report.replacement_chars = raw.count(REPLACEMENT_BYTES)
    report.image_objects = raw.count(b"/Subtype /Image") + raw.count(b"/Subtype/Image")
    # A healthy PDF has essentially none; the corrupted one had ~164,000.
    if report.replacement_chars > 50:
        report.status = CORRUPTED
        report.message = (
            f"File contains {report.replacement_chars:,} UTF-8 replacement characters. "
            "It was damaged by a text-mode copy or download and cannot be repaired. "
            "Re-download the original file."
        )
        return report, []

    try:
        pages = extract_pages(path)
    except Exception as exc:
        report.message = f"PDF could not be opened ({type(exc).__name__})."
        return report, []

    report.pages = len(pages)
    if report.pages == 0:
        report.status, report.message = EMPTY, "PDF has no pages."
        return report, []

    report.text_pages = sum(1 for t in pages if len(t.strip()) >= MIN_PAGE_TEXT_CHARS)
    report.total_chars = sum(len(t) for t in pages)
    ratio = report.text_pages / report.pages
    avg = report.total_chars / report.pages

    if ratio < MIN_TEXT_PAGE_RATIO or avg < MIN_AVG_CHARS_PER_PAGE:
        if report.image_objects > 0:
            report.status = SCANNED
            report.message = (
                f"Only {report.text_pages}/{report.pages} pages contain text and the file has "
                "embedded images: it looks scanned. OCR is required (not supported in the "
                "free Render deployment). Use an official text-based PDF instead."
            )
        else:
            report.status = CORRUPTED
            report.message = (
                f"Only {report.text_pages}/{report.pages} pages yielded text and there are no "
                "images, so the page data is damaged or unreadable."
            )
        return report, []

    if report.text_pages < report.pages:
        report.warnings.append(f"{report.pages - report.text_pages} page(s) have little or no text.")
    report.status, report.message = OK, "PDF is readable."
    return report, pages
