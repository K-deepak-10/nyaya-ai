from app.postprocess import clean_citations, looks_urgent, sanitize_answer, verify_references


def test_html_entities_and_escapes_are_repaired():
    raw = "**FIR**&#x20;means \\*\\*First\\*\\* Information&nbsp;Report &amp; more \\# not a heading"
    out = sanitize_answer(raw)
    assert "&#x20;" not in out and "&nbsp;" not in out and "&amp;" not in out
    assert "\\*" not in out and "\\#" not in out
    assert out.startswith("**FIR** means **First** Information Report & more")


def test_tables_headings_and_lists_survive():
    md = "## Heading\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n1. one\n2. two\n\n- x"
    assert sanitize_answer(md) == md


def test_code_blocks_are_left_untouched():
    md = "text &amp; more\n\n```\na \\* b &amp; c\n```"
    out = sanitize_answer(md)
    assert "a \\* b &amp; c" in out and out.startswith("text & more")


def test_reasoning_tags_and_stray_html_are_removed():
    assert sanitize_answer("<think>secret plan</think>Answer<br>next <script>x</script>") == "Answer\nnext x"


def test_citation_markers_for_nonexistent_sources_are_removed():
    text, cited = clean_citations("A [S1] and B [S2] and C [S9].", 3)
    assert text == "A [S1] and B [S2] and C ." and cited == [1, 2]


def chunk(unit="Section", number="173", doc="bnss", members=None):
    c = {"unit": unit, "number": number, "doc_id": doc}
    if members:
        c["members"] = members
    return c


def test_unverified_section_numbers_are_flagged():
    assert verify_references("See Section 173 and Section 999.", [chunk()]) == ["Section 999"]


def test_verified_numbers_pass_and_articles_use_the_constitution():
    chunks = [chunk(), chunk("Article", "21", "constitution")]
    assert verify_references("Section 173 and Article 21.", chunks) == []
    assert verify_references("Article 173", chunks) == ["Article 173"]


def test_outline_members_count_as_known():
    outline = chunk("Outline", "Part III", "constitution", members=["12", "14", "21"])
    assert verify_references("Article 14 and Article 21", [outline]) == []


def test_urgent_detection():
    assert looks_urgent("My husband is beating me, what can I do?")
    assert looks_urgent("someone is threatening to kill me")
    assert not looks_urgent("What is an FIR?")
