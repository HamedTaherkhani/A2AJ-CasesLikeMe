"""Fields derived from dataset metadata rather than LLM extraction.

The pilot-1 report showed tribunal_division judged unsupported in 23.5% of
records because the division usually lives in the citation/header metadata,
not the reasons text. It is exact and free to derive, so v0.2 removes it from
the extraction schema and computes it here at dataset-assembly time.
"""
from __future__ import annotations

import re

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
