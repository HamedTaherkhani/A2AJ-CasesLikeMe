from cases_like_mine.segmentation.segmenter import classify_heading, segment_text

SAMPLE = """S. D. v. Canada Employment Insurance Commission
Collection
Employment Insurance (EI)
Decision date
2016-04-27
Decision Content
On this page
Overview
[1] The Appellant applied for benefits.
[2] The Commission refused.
Preliminary matters
[3] The hearing was adjourned once.
Analysis
[4] The legal test is whether the Appellant had just cause.
[5] I find that he did.
Conclusion
[6] The appeal is allowed.
"""


def test_segment_types_in_order():
    segs = segment_text(SAMPLE)
    types = [s.segment_type for s in segs]
    assert types == ["header", "other", "facts", "procedural_history",
                     "reasons", "disposition"]


def test_offsets_cover_text_and_are_auditable():
    segs = segment_text(SAMPLE)
    assert segs[0].start_char == 0
    for a, b in zip(segs, segs[1:]):
        assert a.end_char <= b.start_char
    facts = next(s for s in segs if s.segment_type == "facts")
    assert "applied for benefits" in SAMPLE[facts.start_char:facts.end_char]
    assert facts.heading == "Overview"


def test_heading_classifier():
    assert classify_heading("Analysis") == "reasons"
    assert classify_heading("1. Overview") == "facts"
    assert classify_heading("QUESTIONS EN LITIGE") == "reasons"
    assert classify_heading("Décision") == "disposition"
    assert classify_heading("The appellant argued that the decision was wrong.") is None
    assert classify_heading("") is None


def test_no_headings_yields_single_segment():
    segs = segment_text("just one paragraph of text with no structure")
    assert len(segs) == 1
    assert segs[0].segment_type == "header"


def test_french_headings():
    text = "Contenu de la décision\nFaits\ndes faits ici\nAnalyse\nanalyse ici\nDispositif\nl'appel est accueilli\n"
    types = [s.segment_type for s in segment_text(text)]
    assert types == ["header", "facts", "reasons", "disposition"]


def test_prefix_glued_headings():
    text = ("Decision Content\n"
            "On this page\n"
            "Decision [1] The appeal is allowed.\n"
            "Overview [2] The Claimant applied for benefits.\n"
            "Analysis [4] The test is met.\n"
            "Conclusion [9] The appeal is allowed.\n")
    segs = segment_text(text)
    types = [s.segment_type for s in segs]
    assert types == ["header", "other", "disposition", "facts", "reasons",
                     "disposition"]
    assert segs[2].heading == "Decision"
