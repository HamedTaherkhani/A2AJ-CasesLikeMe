"""Statute citation resolver: extracted {act_name, provision} -> laws row and,
when a section is named, the exact law_sections row for one-click display.

Matching is deterministic: normalised exact match on official short titles
(EN and FR), with a few systematic transforms for how decisions actually cite
acts (a spurious trailing "Act" on titles like "Canada Pension Plan", a
leading "the", "(Canada)" suffixes).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ..db import connect


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"^the ", "", s.strip())
    s = re.sub(r"\s+", " ", s)
    return s


# Abbreviations decisions commonly use for the Phase-1 statutes.
_ALIASES = {
    "desda": "department of employment and social development act",
    "desd act": "department of employment and social development act",
    "ei act": "employment insurance act",
    "ita": "income tax act",
    "eta": "excise tax act",
    "chra": "canadian human rights act",
    "oas act": "old age security act",
}


def _variants(name: str) -> list[str]:
    # Drop embedded parentheticals ("... (DESD) Act") before normalising.
    n = _norm(re.sub(r"\([^)]*\)", " ", name))
    n = _ALIASES.get(n, n)
    out = [n, re.sub(r" canada$", "", n)]  # "... Act (Canada)" cites
    for base in list(out):
        if base.endswith(" act"):
            out.append(base[:-4])    # "Canada Pension Plan Act" -> official title
        else:
            out.append(base + " act")
    return out


# "s. 29(c)" / "s.44(1)(b)" / "subsection 53(1)" / "ss. 30-32" / "section 5" -> "29"/"44"/...
_SECTION = re.compile(
    r"(?:s{1,2}\.?|sections?|subsections?|paragraphs?|arts?\.?|articles?)\s*"
    r"(\d+(?:\.\d+)*)", re.IGNORECASE)


def parse_section(provision: str | None) -> str | None:
    if not provision:
        return None
    m = _SECTION.search(provision)
    if m:
        return m.group(1)
    m = re.match(r"\s*(\d+(?:\.\d+)*)", provision)  # bare "29(c)"
    return m.group(1) if m else None


@dataclass
class Resolution:
    law_id: int | None
    section_label: str | None
    law_section_id: int | None


class StatuteResolver:
    def __init__(self, conn):
        self._by_name: dict[str, int] = {}
        for law_id, name_en, name_fr in conn.execute(
                "SELECT id, name_en, name_fr FROM laws"):
            for name in (name_en, name_fr):
                if name:
                    # First law wins on collisions (statutes ingest before regs).
                    self._by_name.setdefault(_norm(name), law_id)
        self._sections: dict[tuple[int, str], int] = {}
        for sec_id, law_id, label in conn.execute(
                "SELECT id, law_id, section_label FROM law_sections WHERE lang='en'"):
            self._sections.setdefault((law_id, label), sec_id)
        for sec_id, law_id, label in conn.execute(
                "SELECT id, law_id, section_label FROM law_sections WHERE lang='fr'"):
            self._sections.setdefault((law_id, label), sec_id)

    def resolve(self, act_name: str, provision: str | None) -> Resolution:
        law_id = None
        for v in _variants(act_name):
            if v in self._by_name:
                law_id = self._by_name[v]
                break
        label = parse_section(provision)
        section_id = self._sections.get((law_id, label)) if law_id and label else None
        return Resolution(law_id, label, section_id)


def link_run(run_id: str) -> dict[str, int]:
    """Resolve statutes_cited for every attempt-1 record of a run into
    statute_links. Returns counters."""
    stats = {"citations": 0, "law_resolved": 0, "section_resolved": 0}
    with connect() as conn:
        resolver = StatuteResolver(conn)
        rows = conn.execute(
            "SELECT decision_id, record FROM outcome_extractions"
            " WHERE run_id=%s AND attempt=1", (run_id,)).fetchall()
        inserts = []
        for decision_id, record in rows:
            for seq, cite in enumerate(record.get("statutes_cited") or []):
                res = resolver.resolve(cite.get("act_name") or "",
                                       cite.get("provision"))
                stats["citations"] += 1
                stats["law_resolved"] += res.law_id is not None
                stats["section_resolved"] += res.law_section_id is not None
                inserts.append((decision_id, run_id, seq, cite.get("act_name"),
                                cite.get("provision"), res.law_id,
                                res.section_label, res.law_section_id))
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO statute_links (decision_id, run_id, seq, act_name,
                    provision, law_id, section_label, law_section_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (decision_id, run_id, seq) DO UPDATE SET
                    act_name=EXCLUDED.act_name, provision=EXCLUDED.provision,
                    law_id=EXCLUDED.law_id, section_label=EXCLUDED.section_label,
                    law_section_id=EXCLUDED.law_section_id
                """, inserts)
        conn.commit()
    return stats
