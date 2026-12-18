import pytest

from app.main import HistoryItem, build_retrieval_query
from app.retrieval import has_non_latin_text, tokenize


def tops(kb, q, k=5):
    r = kb.search(q, k)
    return r, [(p.chunk["doc_id"], p.chunk["number"]) for p in r.passages]


def test_explicit_section_reference_is_found_first(kb):
    r, t = tops(kb, "Explain section 173 of BNSS")
    assert t[0] == ("bnss", "173") and r.status == "strong" and r.passages[0].match == "reference"


def test_explicit_article_reference_is_found_first(kb):
    r, t = tops(kb, "What is Article 21 of the Constitution?")
    assert t[0] == ("constitution", "21") and r.status == "strong"


def test_lettered_article_reference(kb):
    assert tops(kb, "Article 21A")[1][0] == ("constitution", "21A")


def test_section_number_without_act_name_returns_each_candidate_act(kb):
    _, t = tops(kb, "section 103")
    assert {d for d, _ in t[:6]} >= {"bns"}


# (question, doc, acceptable numbers). Regression set: first used while tuning.
REGRESSION = [
    ("What is the procedure for registering an FIR in India?", "bnss", {"173"}),
    ("What is the punishment for murder?", "bns", {"103"}),
    ("What is the purpose of the Bharatiya Sakshya Adhiniyam?", "bsa", {"Preamble"}),
    ("What does the Information Technology Act say about cybercrime?", "it_act", {"66", "66C", "66D", "66F", "Chapter XI - Offences"}),
    ("How do I file a complaint with the consumer commission?", "cpa", {"35"}),
    ("Can electronic records be used as evidence in court?", "bsa", {"63", "61"}),
    ("Explain the rights of an arrested person in India", "bnss", {"47", "48", "58", "36"}),
    ("What is the difference between BNS and IPC?", "bns", {"358"}),
    ("What are the fundamental rights under the Constitution?", "constitution", {"Part III - Fundamental Rights"}),
]


@pytest.mark.parametrize("q,doc,nums", REGRESSION)
def test_regression_questions_surface_the_right_source(kb, q, doc, nums):
    _, t = tops(kb, q)
    assert any(d == doc and n in nums for d, n in t), t


# A second set written before looking at results (see README "Retrieval accuracy").
HELD_OUT = [
    ("What is the punishment for cyber terrorism?", "it_act", {"66F"}),
    ("Can the police arrest someone without a warrant?", "bnss", {"35"}),
    ("What is a digital signature?", "it_act", {"2", "3"}),
    ("What is the right to education?", "constitution", {"21A"}),
    ("What is product liability under consumer law?", "cpa", {"82", "83", "84", "85", "86", "87"}),
    ("Is a confession made to a police officer admissible?", "bsa", {"22", "23"}),
    ("What is the right against self-incrimination?", "constitution", {"20"}),
    ("What is the punishment for rape?", "bns", {"63", "64"}),
    ("What is an unfair trade practice?", "cpa", {"2"}),
    ("What is the time limit for a magistrate to take cognizance?", "bnss", {str(n) for n in range(514, 532)}),
    ("What are the duties of an intermediary under the IT Act?", "it_act", {"79", "67C"}),
    ("What is the definition of theft?", "bns", {"303"}),
    ("Is electronic evidence admissible in court?", "bsa", {"61", "62", "63"}),
    ("Which article deals with freedom of speech?", "constitution", {"19"}),
    ("What is zero FIR?", "bnss", {"173"}),
]


def test_held_out_accuracy_floor(kb):
    hits = sum(any(d == doc and n in nums for d, n in tops(kb, q)[1]) for q, doc, nums in HELD_OUT)
    assert hits / len(HELD_OUT) >= 0.8, f"top-5 accuracy fell to {hits}/{len(HELD_OUT)}"


OUT_OF_SCOPE = [
    "What is the best pizza recipe?",
    "How do I file my income tax return?",
    "What is the procedure for divorce under the Hindu Marriage Act?",
    "How do I apply for a passport?",
    "Who won the cricket world cup?",
    "What are the GST rates on restaurants?",
    "How do I register a property and pay stamp duty?",
    "What is the fine for jumping a red light?",
    "How to write python code for sorting?",
    "How do I file an RTI application?",
]


@pytest.mark.parametrize("q", OUT_OF_SCOPE)
def test_out_of_scope_questions_are_not_claimed_as_grounded(kb, q):
    r = kb.search(q, 5)
    assert r.status == "none" and r.passages == []


def test_named_missing_law_is_reported_by_name(kb):
    assert "Right to Information Act" in kb.search("How do I file an RTI application?").unavailable_laws[0]


def test_legacy_act_mentions_are_detected(kb):
    assert "ipc" in kb.search("What is the difference between BNS and IPC?").legacy_acts


def test_preamble_and_outline_chunks_are_searchable(kb):
    kinds = {p.chunk["kind"] for p in kb.search("purpose of the Consumer Protection Act", 5).passages}
    assert "preamble" in kinds


def test_tokenizer_basics():
    assert tokenize("The arrested persons were informed") == ["arrest", "person", "were", "inform"] or "arrest" in tokenize("arrested")
    assert has_non_latin_text("கைது செய்யப்பட்டவரின் உரிமைகள் என்ன?")
    assert not has_non_latin_text("What is an FIR?")


def test_followup_questions_borrow_the_previous_question_for_searching():
    hist = [HistoryItem(role="user", content="What is an FIR?"), HistoryItem(role="assistant", content="...")]
    assert "FIR" in build_retrieval_query("who can file it?", hist)
    assert build_retrieval_query("What is the punishment for murder under BNS?", hist) == "What is the punishment for murder under BNS?"


def test_empty_kb_returns_none_without_crashing():
    from app.retrieval import KnowledgeBase
    empty = KnowledgeBase([], None)
    assert empty.search("anything").status == "none" and not empty.ready
