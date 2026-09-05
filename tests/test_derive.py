from cases_like_mine.extraction.derive import derive_tribunal_division


def test_chrt():
    assert derive_tribunal_division("CHRT", "2024 CHRT 82") == "chrt"


def test_sst_coded_citations():
    assert derive_tribunal_division("SST", "2016 SSTADEI 237") == "sst_appeal_division"
    assert derive_tribunal_division("SST", "2015 SSTAD 626") == "sst_appeal_division"
    assert (derive_tribunal_division("SST", "2015 SSTGDIS 77")
            == "sst_general_division_income_security")
    assert (derive_tribunal_division("SST", "2016 SSTGDEI 12")
            == "sst_general_division_ei")


def test_sst_unified_citation_falls_back_to_header():
    text = "AA v Canada Employment Insurance Commission\nDivision\nAppeal Division\n"
    assert derive_tribunal_division("SST", "2022 SST 619", text=text) == "sst_appeal_division"
    text = ("BB v CEIC\nDivision\nGeneral Division - Employment Insurance Section\n")
    assert derive_tribunal_division("SST", "2022 SST 700", text=text) == "sst_general_division_ei"
    assert derive_tribunal_division("SST", "2022 SST 1", text="no header") == "unknown"


def test_tcc_docket_track():
    assert (derive_tribunal_division("TCC", "2004 TCC 356", "2003-1674(IT)I")
            == "tcc_informal_procedure")
    assert (derive_tribunal_division("TCC", "2005 TCC 1", "2005-241(GST)G")
            == "tcc_general_procedure")
    text = "Docket: 2003-1674(IT)I\nBETWEEN:\n"
    assert (derive_tribunal_division("TCC", "2004 TCC 356", None, text)
            == "tcc_informal_procedure")
    assert derive_tribunal_division("TCC", "2004 TCC 1") == "unknown"


def test_sst_case_type_from_collection():
    from cases_like_mine.extraction.derive import derive_sst_case_type
    t = "S. D. v. CEIC\nCollection\nEmployment Insurance (EI)\nDecision date\n"
    assert derive_sst_case_type(t) == "ei_benefits"
    t = "J. R. v. Minister\nCollection\nCanada Pension Plan (CPP) disability\n"
    assert derive_sst_case_type(t) == "cpp_disability"
    t = "X v. Y\nCollection\nOther Canada Pension Plan (CPP)\n"
    assert derive_sst_case_type(t) == "cpp_other"
    fr = "A c. B\nCollection\nAssurance-emploi (AE)\n"
    assert derive_sst_case_type(None, fr) == "ei_benefits"
    assert derive_sst_case_type("no header here") is None


def test_sst_applicant_role_from_style_of_cause():
    from cases_like_mine.extraction.derive import derive_sst_applicant_role
    f = derive_sst_applicant_role
    assert f("S. D. v. Canada Employment Insurance Commission") == "claimant_or_beneficiary"
    assert f("SM v Canada Employment Insurance Commission") == "claimant_or_beneficiary"
    assert f("Canada Employment Insurance Commission v. A. S.") == "commission"
    assert f("Minister of Employment and Social Development v. J. K.") == "minister_or_government"
    assert f("The Estate of SP v. Minister of Employment and Social Development") == "claimant_or_beneficiary"
    assert f("E. W. Inc. v. Canada Employment Insurance Commission") == "employer_or_service_provider"
    assert f("Commission de l’assurance-emploi du Canada c. A. S.") == "commission"


def test_tcc_case_type_and_role_from_docket():
    from cases_like_mine.extraction.derive import (derive_tcc_applicant_role,
                                                   derive_tcc_case_type)
    text = "Godin c. La Reine\nFile numbers\n2003-1674(IT)I\n"
    assert derive_tcc_case_type(None, text) == "income_tax"
    assert derive_tcc_applicant_role(None, text) == "taxpayer"
    assert derive_tcc_case_type("2005-241(GST)G", None) == "gst_hst"
    assert derive_tcc_applicant_role("2005-241(GST)G", None) == "taxpayer"
    # EI insurability: case type derives, role stays with the LLM
    assert derive_tcc_case_type("2019-100(EI)", None) == "ei_benefits"
    assert derive_tcc_applicant_role("2019-100(EI)", None) is None
    assert derive_tcc_case_type(None, "no docket here") is None


def test_chrt_applicant_role():
    from cases_like_mine.extraction.derive import derive_chrt_applicant_role
    assert derive_chrt_applicant_role("Mohamed v. Royal Bank of Canada") == "complainant"
    assert (derive_chrt_applicant_role(
        "Canadian Human Rights Commission v. Pankiw") == "commission")
    assert (derive_chrt_applicant_role(
        None, "Commission canadienne des droits de la personne c. X") == "commission")


def test_derived_fields_tcc_chrt():
    from cases_like_mine.extraction.extractor import derived_fields
    d = derived_fields("TCC", "Godin c. La Reine", None,
                       "File numbers\n2003-1674(IT)I\n", None)
    assert d == {"case_type": "income_tax", "applicant_role": "taxpayer"}
    d = derived_fields("CHRT", "Mohamed v. Royal Bank of Canada", None, "x", None)
    assert d == {"case_type": "discrimination", "applicant_role": "complainant"}
