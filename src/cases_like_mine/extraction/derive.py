"""Fields derived from dataset metadata rather than LLM extraction.

The pilot-1 report showed tribunal_division judged unsupported in 23.5% of
records because the division usually lives in the citation/header metadata,
not the reasons text. It is exact and free to derive, so v0.2 removes it from
the extraction schema and computes it here at dataset-assembly time.
"""
from __future__ import annotations

import re

# SST headers carry a "Collection" line naming the benefit programme; the full
# corpus uses exactly four values (plus French equivalents), so case_type is
# derivable without an LLM.
_SST_COLLECTION_MAP = {
    "employment insurance (ei)": "ei_benefits",
    "assurance-emploi (ae)": "ei_benefits",
    "canada pension plan (cpp) disability": "cpp_disability",
    "régime de pensions du canada (rpc) – invalidité": "cpp_disability",
    "other canada pension plan (cpp)": "cpp_other",
    "régime de pensions du canada (rpc) – autre": "cpp_other",
    "old age security (oas) and guaranteed income supplement (gis)": "oas_gis",
    "sécurité de la vieillesse (sv) et supplément de revenu garanti (srg)": "oas_gis",
}


def derive_sst_case_type(text_en: str | None, text_fr: str | None = None) -> str | None:
    """Read the benefit programme from the SST header's Collection line.
    Returns None when no header line matches (caller falls back to extraction)."""
    for text in (text_en, text_fr):
        if not text:
            continue
        lines = text[:1500].split("\n")
        for i, line in enumerate(lines[:-1]):
            if line.strip() == "Collection":
                return _SST_COLLECTION_MAP.get(lines[i + 1].strip().lower())
    return None


_GOV_COMMISSION = re.compile(r"^(the )?(canada employment insurance )?commission",
                             re.IGNORECASE)
_GOV_MINISTER = re.compile(r"^(the )?minist(er|re)", re.IGNORECASE)
_ESTATE = re.compile(r"^(the )?(estate|succession) ", re.IGNORECASE)
_COMPANY = re.compile(r"\b(inc|ltd|ltée|llp|corp|co|company|société)\b\.?",
                      re.IGNORECASE)
_PARTY_SPLIT = re.compile(r"\s+(?:v\.?|c\.|vs\.?|and|et)\s+")


def derive_sst_applicant_role(name_en: str | None,
                              name_fr: str | None = None) -> str | None:
    """Classify who brought the SST proceeding from the style of cause: the
    first-named party is the appellant before the Tribunal."""
    name = name_en or name_fr
    if not name:
        return None
    first = _PARTY_SPLIT.split(name.strip(), maxsplit=1)[0].strip()
    if _GOV_COMMISSION.match(first):
        return "commission"
    if _GOV_MINISTER.match(first):
        return "minister_or_government"
    if _ESTATE.match(first):
        return "claimant_or_beneficiary"
    if _COMPANY.search(first):
        return "employer_or_service_provider"
    # Remaining SST appellants are anonymised individuals ("S. D.", "SM").
    return "claimant_or_beneficiary"


# TCC docket numbers name the statute track: "2003-1674(IT)I" is an Income Tax
# appeal, "(GST)" a GST/HST appeal, "(EI)"/"(CPP)"/"(OAS)" insurability or
# coverage appeals under those programmes. Validated against judged gpt-5-mini
# extractions at ~96% agreement.
_TCC_DOCKET_CODE = re.compile(r"\((IT|GST|EI|CPP|OAS)\)")
_TCC_CASE_TYPE = {"IT": "income_tax", "GST": "gst_hst", "EI": "ei_benefits",
                  "CPP": "cpp_other", "OAS": "oas_gis"}


def _tcc_docket_code(citation2: str | None, text_en: str | None,
                     text_fr: str | None) -> str | None:
    for source in (citation2 or "", (text_en or "")[:3000], (text_fr or "")[:3000]):
        m = _TCC_DOCKET_CODE.search(source)
        if m:
            return m.group(1)
    return None


def derive_tcc_case_type(citation2: str | None, text_en: str | None,
                         text_fr: str | None = None) -> str | None:
    code = _tcc_docket_code(citation2, text_en, text_fr)
    return _TCC_CASE_TYPE.get(code) if code else None


def derive_tcc_applicant_role(citation2: str | None, text_en: str | None,
                              text_fr: str | None = None) -> str | None:
    """TCC appellants on tax dockets are the taxpayer. EI/CPP/OAS insurability
    appeals may be brought by workers or employers, so those stay with the LLM."""
    return "taxpayer" if _tcc_docket_code(citation2, text_en, text_fr) in ("IT", "GST") else None


def derive_chrt_applicant_role(name_en: str | None,
                               name_fr: str | None = None) -> str:
    """CHRT complaints are brought by the complainant unless the style of cause
    names the Human Rights Commission first."""
    name = name_en or name_fr or ""
    first = re.split(r"\s+(?:v\.?|c\.)\s+", name.strip(), maxsplit=1)[0]
    if re.search(r"commission", first, re.IGNORECASE):
        return "commission"
    return "complainant"


# SST neutral citations encode division and benefit line:
#   2016 SSTADEI 237  -> Appeal Division, Employment Insurance
#   2015 SSTGDIS 77   -> General Division, Income Security
#   2015 SSTAD 626    -> Appeal Division (line unknown)
#   2022 SST 619      -> unified style, division not encoded
_SST = re.compile(r"\bSST(AD|GD)?(EI|IS)?\b")

# TCC docket numbers encode the procedure track:
#   2003-1674(IT)I  -> Informal Procedure;  2005-241(GST)G -> General Procedure
_TCC_TRACK = re.compile(r"\((?:IT|GST|EI|CPP|OAS|GSTC?)\)\s*(I|G|APP)\b")


def derive_tribunal_division(forum: str, citation: str | None,
                             citation2: str | None = None,
                             text: str | None = None) -> str:
    """Return the v0.1-vocabulary tribunal_division value for a decision,
    from citation metadata (and, for TCC, the docket line in the header)."""
    if forum == "CHRT":
        return "chrt"

    if forum == "SST":
        m = _SST.search(citation or "")
        if m:
            division, line = m.groups()
            if division == "AD":
                return "sst_appeal_division"
            if division == "GD":
                return ("sst_general_division_ei" if line == "EI"
                        else "sst_general_division_income_security" if line == "IS"
                        else "unknown")
        # Unified "2022 SST 619" style or French-only citation: try text header.
        head = (text or "")[:1500]
        if "Appeal Division" in head or "Division d'appel" in head or "Division d’appel" in head:
            return "sst_appeal_division"
        if "General Division" in head or "Division générale" in head:
            if "Employment Insurance" in head or "assurance-emploi" in head:
                return "sst_general_division_ei"
            if "Income Security" in head or "sécurité du revenu" in head:
                return "sst_general_division_income_security"
        return "unknown"

    if forum == "TCC":
        for source in (citation2 or "", (text or "")[:2000]):
            m = _TCC_TRACK.search(source)
            if m:
                return ("tcc_informal_procedure" if m.group(1) == "I"
                        else "tcc_general_procedure")
        head = (text or "")[:3000]
        if "Informal Procedure" in head or "procédure informelle" in head:
            return "tcc_informal_procedure"
        if "General Procedure" in head or "procédure générale" in head:
            return "tcc_general_procedure"
        return "unknown"

    return "unknown"
