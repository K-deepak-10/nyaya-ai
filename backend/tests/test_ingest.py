import json
import shutil

import pytest

from app import ingest as ing
from app.config import BASE_DIR

KB = BASE_DIR / "knowledge_base"
DATA = BASE_DIR / "data"


@pytest.fixture(scope="module")
def manifest_and_chunks():
    manifest, chunks = ing.read_kb(KB)
    assert manifest, "run `python -m app.ingest` first"
    return manifest, chunks


def find(chunks, doc, number, part=1):
    return next(c for c in chunks if c["doc_id"] == doc and c["number"] == number and c["part_index"] == part and c["kind"] == "section")


def test_all_six_documents_ingested_and_verified(manifest_and_chunks):
    manifest, _ = manifest_and_chunks
    docs = {d["doc_id"]: d for d in manifest["documents"]}
    assert set(docs) == {"constitution", "bns", "bnss", "bsa", "it_act", "cpa"}
    for d in docs.values():
        assert d["status"] == "ok", d["message"]
        assert d["toc_coverage"] >= 0.99, (d["doc_id"], d["toc_missing"])
        assert d["chunks"] > 0


def test_expected_unit_counts(manifest_and_chunks):
    docs = {d["doc_id"]: d for d in manifest_and_chunks[0]["documents"]}
    assert docs["bns"]["units_parsed"] == 358
    assert docs["bnss"]["units_parsed"] == 531
    assert docs["bsa"]["units_parsed"] == 170
    assert docs["cpa"]["units_parsed"] == 107


def test_currency_dates_captured(manifest_and_chunks):
    docs = {d["doc_id"]: d for d in manifest_and_chunks[0]["documents"]}
    assert docs["bns"]["as_on"] == "6th October, 2025"
    assert docs["it_act"]["as_on"] == "27th June, 2025"
    assert docs["cpa"]["as_on"] == "1st September, 2026"
    assert docs["constitution"]["as_on"] == "10th September, 2026"


@pytest.mark.parametrize("doc,number,title_part,page,text_part", [
    ("bns", "103", "Punishment for murder", 47, "Whoever commits murder shall be punished with death"),
    ("bnss", "173", "Information in cognizable cases", 69, "cognizable offence"),
    ("constitution", "14", "Equality before law", 37, "equal protection of the laws"),
    ("constitution", "21", "Protection of life and personal liberty", 42, "procedure established by law"),
    ("constitution", "21A", "Right to education", 42, "six to fourteen years"),
    ("bsa", "1", "Short title", 10, "Bharatiya Sakshya Adhiniyam, 2023"),
    ("it_act", "66F", "cyber terrorism", 27, "cyber terrorism"),
    ("cpa", "35", "complaint shall be made", 21, "District Commission"),
])
def test_known_sections_are_correct(manifest_and_chunks, doc, number, title_part, page, text_part):
    c = find(manifest_and_chunks[1], doc, number)
    assert title_part.lower() in c["title"].lower()
    assert c["page_start"] == page
    assert text_part.lower() in c["text"].lower()


def test_it_act_66a_is_recorded_as_omitted_not_invented(manifest_and_chunks):
    c = find(manifest_and_chunks[1], "it_act", "66A")
    assert "omitted" in c["text"].lower()
    assert "death" not in c["text"].lower()


def test_footnotes_are_separated_from_statutory_text(manifest_and_chunks):
    c = find(manifest_and_chunks[1], "constitution", "21A")
    assert c["text"].count("Ins. by the Constitution") == 0
    assert "Eighty-sixth Amendment" in c["notes"]


def test_chunk_integrity(manifest_and_chunks):
    _, chunks = manifest_and_chunks
    ids = [c["id"] for c in chunks]
    assert len(ids) == len(set(ids)), "duplicate chunk ids"
    for c in chunks:
        assert len(c["text"].strip()) >= 15, c["id"]
        assert len(c["text"]) < 4000, c["id"]
        assert c["page_start"] <= c["page_end"]
        assert c["source_file"].endswith(".pdf") and len(c["pdf_sha256"]) == 64


def test_all_twelve_schedules_and_special_chunks_exist(manifest_and_chunks):
    _, chunks = manifest_and_chunks
    names = {c["number"] for c in chunks if c["kind"] == "schedule" and c["doc_id"] == "constitution"}
    assert len({n for n in names if n.endswith("Schedule")}) == 12
    assert sum(c["kind"] == "preamble" for c in chunks) == 6
    assert any(c["kind"] == "outline" and "Fundamental Rights" in c["number"] for c in chunks)


def test_saved_knowledge_base_matches_the_pdfs_on_disk():
    assert ing.check(DATA, KB, log=lambda *_: None)


# ---- incremental updates, without duplicates -------------------------------------------
@pytest.fixture
def mini(tmp_path):
    data, kb = tmp_path / "data", tmp_path / "kb"
    data.mkdir()
    for f in ("bsa_2023.pdf", "consumer_protection_act.pdf"):
        shutil.copy(DATA / f, data / f)
    reg = [d for d in ing.load_registry(DATA) if d["doc_id"] in ("bsa", "cpa")]
    (data / "documents.json").write_text(json.dumps({"documents": reg}))
    return data, kb


def test_rerun_is_idempotent_and_reuses_unchanged_documents(mini):
    data, kb = mini
    logs: list[str] = []
    m1 = ing.ingest(data, kb, log=logs.append)
    first = (kb / "chunks.jsonl").read_text()
    logs.clear()
    m2 = ing.ingest(data, kb, log=logs.append)
    assert all("[unchanged]" in line for line in logs), logs
    assert (kb / "chunks.jsonl").read_text() == first
    assert m1["total_chunks"] == m2["total_chunks"]


def test_changed_pdf_is_reprocessed_without_duplicating_chunks(mini):
    data, kb = mini
    m1 = ing.ingest(data, kb, log=lambda *_: None)
    with open(data / "bsa_2023.pdf", "ab") as fh:   # harmless trailing bytes -> new sha256
        fh.write(b"\n%edited\n")
    logs: list[str] = []
    m2 = ing.ingest(data, kb, log=logs.append)
    assert any("bsa_2023.pdf" in l and "[unchanged]" not in l for l in logs)
    assert any("consumer_protection_act.pdf" in l and "[unchanged]" in l for l in logs)
    _, chunks = ing.read_kb(kb)
    ids = [c["id"] for c in chunks]
    assert len(ids) == len(set(ids)) and m1["total_chunks"] == m2["total_chunks"]


def test_unregistered_pdf_fails_loudly_instead_of_being_skipped(mini):
    data, kb = mini
    shutil.copy(DATA / "bns_2023.pdf", data / "surprise.pdf")
    with pytest.raises(ValueError, match="surprise.pdf"):
        ing.ingest(data, kb, log=lambda *_: None)


def test_corrupted_document_is_reported_not_silently_dropped(mini):
    data, kb = mini
    raw = (data / "bsa_2023.pdf").read_bytes()
    (data / "bsa_2023.pdf").write_bytes(raw.decode("utf-8", "replace").encode())
    manifest = ing.ingest(data, kb, log=lambda *_: None)
    bsa = next(d for d in manifest["documents"] if d["doc_id"] == "bsa")
    assert bsa["status"] == "corrupted" and bsa["chunks"] == 0
    assert any(d["doc_id"] == "cpa" and d["status"] == "ok" for d in manifest["documents"])
    assert ing.check(data, kb, log=lambda *_: None) is False
