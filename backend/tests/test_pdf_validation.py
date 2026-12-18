from pathlib import Path

import pytest
from PIL import Image

from app.config import BASE_DIR
from app.pdf_validation import CORRUPTED, EMPTY, ERROR, OK, SCANNED, validate_pdf

DATA = BASE_DIR / "data"


@pytest.mark.parametrize("name", [
    "constitution_of_india.pdf", "bns_2023.pdf", "bnss_2023.pdf",
    "bsa_2023.pdf", "information_technology_act.pdf", "consumer_protection_act.pdf",
])
def test_each_shipped_pdf_is_valid(name):
    report, pages = validate_pdf(DATA / name)
    assert report.status == OK, report.message
    assert report.replacement_chars == 0
    assert report.text_pages == report.pages == len(pages)


def test_detects_the_exact_corruption_that_broke_the_original_project(tmp_path):
    """Text-mode round trip turns binary bytes into U+FFFD, destroying compressed streams."""
    original = (DATA / "bsa_2023.pdf").read_bytes()
    damaged = tmp_path / "damaged.pdf"
    damaged.write_bytes(original.decode("utf-8", errors="replace").encode("utf-8"))
    report, pages = validate_pdf(damaged)
    assert report.status == CORRUPTED
    assert "replacement" in report.message.lower()
    assert pages == []


def test_detects_scanned_image_only_pdf(tmp_path):
    img = Image.new("RGB", (600, 800), "white")
    for i in range(3):
        img.save(tmp_path / "scan.pdf", save_all=True, append_images=[img] * 2)
    report, pages = validate_pdf(tmp_path / "scan.pdf")
    assert report.status == SCANNED
    assert "ocr" in report.message.lower()
    assert pages == []


def test_empty_and_non_pdf_and_missing_files(tmp_path):
    (tmp_path / "empty.pdf").write_bytes(b"")
    (tmp_path / "text.pdf").write_text("hello, I am not a pdf")
    assert validate_pdf(tmp_path / "empty.pdf")[0].status == EMPTY
    r = validate_pdf(tmp_path / "text.pdf")[0]
    assert r.status == ERROR and "not a pdf" in r.message.lower()
    assert validate_pdf(tmp_path / "nope.pdf")[0].status == ERROR
