from cases_like_mine.linking.paragraphs import anchor_paragraphs
from cases_like_mine.linking.statutes import _norm, _variants, parse_section


def test_anchor_basic_sequence():
    text = "Header stuff\n[1] First para. [2] Second para.\n[3] Third."
    a = anchor_paragraphs(text)
    assert sorted(a) == [1, 2, 3]
    s, e = a[2]
    assert text[s:e].startswith("[2] Second")
    assert a[3][1] == len(text)


def test_anchor_ignores_years_and_quoted_refs():
    # [2016] is a year; [15] is a quoted paragraph from another case
    text = "[1] Cites Smith, [2016] 1 SCR 99 at [15], see below. [2] Next."
    a = anchor_paragraphs(text)
    assert sorted(a) == [1, 2]


def test_anchor_allows_small_gaps_and_restart():
    text = "[1] a [2] b [4] c (three was garbled) [1] order restart [2] end"
    a = anchor_paragraphs(text)
    assert 4 in a and 2 in a
    # restart does not clobber the first [1]
    assert a[1][0] == 0


def test_norm_and_variants():
    assert _norm("The Employment Insurance Act") == "employment insurance act"
    assert "canada pension plan" in _variants("Canada Pension Plan Act")
    assert "income tax act" in _variants("Income Tax Act (Canada)")


def test_parse_section():
    assert parse_section("s. 29(c)") == "29"
    assert parse_section("s.44(1)(b)") == "44"
    assert parse_section("subsection 53(1)") == "53"
    assert parse_section("ss. 30-32") == "30"
    assert parse_section("section 5.1") == "5.1"
    assert parse_section("29(c)") == "29"
    assert parse_section("art. 58") == "58"
    assert parse_section(None) is None
    assert parse_section("Schedule B") is None
