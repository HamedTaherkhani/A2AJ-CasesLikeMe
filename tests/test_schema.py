from cases_like_mine.extraction.extractor import (consistency_report,
                                                  load_schema, validate_record)

VALID_RECORD = {
    "case_type": "ei_benefits",
    "applicant_role": "claimant_or_beneficiary",
    "winner": "applicant",
    "outcome": "allowed",
    "remedy_types": ["benefits_granted_or_adjusted"],
    "remedy_amount_cad": None,
    "key_holdings": [{"holding": "The claimant had just cause to leave.",
                      "paragraph_refs": ["12"]}],
    "statutes_cited": [{"act_name": "Employment Insurance Act",
                        "provision": "s. 29(c)"}],
    "argument_outcomes": [{"argument": "Leaving was the only reasonable option.",
                           "raised_by": "applicant", "outcome": "accepted",
                           "paragraph_refs": ["10", "12"]}],
    "representation": {"applicant": "self_represented", "respondent": "lawyer"},
    "low_confidence_fields": [],
}


def test_valid_record_passes():
    assert validate_record(VALID_RECORD) == []


def test_bad_enum_fails():
    bad = dict(VALID_RECORD, winner="the-crown")
    assert validate_record(bad)


def test_missing_field_fails():
    bad = {k: v for k, v in VALID_RECORD.items() if k != "outcome"}
    assert validate_record(bad)


def test_v02_removed_tribunal_division():
    bad = dict(VALID_RECORD, tribunal_division="chrt")
    assert validate_record(bad)  # additionalProperties: false rejects it


def test_v02_remedy_enum_consolidated():
    bad = dict(VALID_RECORD, remedy_types=["benefits_granted"])  # v0.1 value
    assert validate_record(bad)


def test_v02_low_confidence_fields_constrained():
    bad = dict(VALID_RECORD, low_confidence_fields=["representation.respondent"])
    assert validate_record(bad)
    ok = dict(VALID_RECORD, low_confidence_fields=["representation"])
    assert validate_record(ok) == []


def test_strict_schema_has_no_dollar_keys():
    assert not any(k.startswith("$") for k in load_schema(strip_meta=True))


def test_consistency_report_flags_disagreement():
    r2 = dict(VALID_RECORD, winner="respondent",
              remedy_types=["benefits_granted_or_adjusted", "costs"])
    rep = consistency_report([VALID_RECORD, r2])
    assert not rep["winner"]["agree"]
    assert rep["outcome"]["agree"]
    assert not rep["remedy_types"]["agree"]


def test_v03_represented_type_unknown_accepted():
    ok = dict(VALID_RECORD, representation={
        "applicant": "represented_type_unknown", "respondent": "unknown"})
    assert validate_record(ok) == []


def test_schema_without_removes_fields():
    from cases_like_mine.extraction.extractor import schema_without
    s = load_schema(strip_meta=True)
    sub = schema_without(s, {"case_type", "applicant_role"})
    assert "case_type" not in sub["properties"]
    assert "applicant_role" not in sub["required"]
    # original untouched
    assert "case_type" in s["properties"]


def test_derived_fields_sst_and_other_forums():
    from cases_like_mine.extraction.extractor import derived_fields
    text = "S. D. v. CEIC\nCollection\nEmployment Insurance (EI)\n"
    d = derived_fields("SST", "S. D. v. Canada Employment Insurance Commission",
                       None, text, None)
    assert d == {"case_type": "ei_benefits",
                 "applicant_role": "claimant_or_beneficiary"}
    assert derived_fields("TCC", "Marshall v. The Queen", None, "text", None) == {}


def test_sst_merge_produces_valid_record():
    from cases_like_mine.extraction.extractor import derived_fields
    text = "J. R. v. Minister\nCollection\nCanada Pension Plan (CPP) disability\n"
    derived = derived_fields("SST", "J. R. v. Minister of Employment and Social Development",
                             None, text, None)
    llm_part = {k: v for k, v in VALID_RECORD.items() if k not in derived}
    merged = {**llm_part, **derived}
    assert validate_record(merged) == []
    assert merged["case_type"] == "cpp_disability"
