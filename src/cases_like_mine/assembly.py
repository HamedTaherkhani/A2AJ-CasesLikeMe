"""Assemble the publishable structured-outcome dataset.

Merges, per decision: dataset metadata, deterministically derived fields, the
LLM-extracted record, resolved statute links, paragraph-anchor validation, and
per-record quality signals (truncation, self-flagged low-confidence fields,
judge verdicts where the decision was in the QA sample). Output is JSONL plus
a generated DATASHEET.md skeleton with measured quality numbers.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from .config import SCHEMA_VERSION
from .db import connect
from .extraction.derive import derive_tribunal_division

BATCH = 500


def _para_refs(record: dict) -> set[int]:
    out: set[int] = set()
    for coll in ("key_holdings", "argument_outcomes"):
        for item in record.get(coll) or []:
            for ref in item.get("paragraph_refs") or []:
                digits = "".join(c for c in str(ref).split("-")[0] if c.isdigit())
                if digits:
                    out.add(int(digits))
    return out


def assemble(run_id: str, out_dir: str | Path) -> dict:
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    data_file = out_path / f"cases_like_mine_outcomes_v{SCHEMA_VERSION}.jsonl"

    stats = Counter()
    unflagged_args = Counter()  # judge verdicts on argument_outcomes, by flagged/not
    last_id = 0
    with connect() as conn, data_file.open("w") as fh:
        while True:
            rows = conn.execute(
                """
                SELECT d.id, d.forum, d.citation_en, d.citation_fr, d.citation2_en,
                       d.name_en, d.name_fr, d.decision_date, d.url_en, d.url_fr,
                       d.upstream_license, left(d.text_en, 3000), left(d.text_fr, 3000),
                       e.record, e.model, e.truncated
                FROM decisions d
                JOIN outcome_extractions e ON e.decision_id = d.id
                    AND e.run_id = %s AND e.schema_version = %s AND e.attempt = 1
                WHERE d.id > %s ORDER BY d.id LIMIT %s
                """, (run_id, SCHEMA_VERSION, last_id, BATCH)).fetchall()
            if not rows:
                break
            last_id = rows[-1][0]
            ids = [r[0] for r in rows]

            links = defaultdict(list)
            for did, seq, law_id, label, sec_id, name_en, cit_en in conn.execute(
                    """
                    SELECT sl.decision_id, sl.seq, sl.law_id, sl.section_label,
                           sl.law_section_id, l.name_en, l.citation_en
                    FROM statute_links sl LEFT JOIN laws l ON l.id = sl.law_id
                    WHERE sl.run_id = %s AND sl.decision_id = ANY(%s)
                    ORDER BY sl.decision_id, sl.seq
                    """, (run_id, ids)):
                links[did].append((seq, law_id, label, sec_id, name_en, cit_en))

            paras = defaultdict(set)
            for did, n in conn.execute(
                    "SELECT DISTINCT decision_id, para_no FROM decision_paragraphs"
                    " WHERE decision_id = ANY(%s)", (ids,)):
                paras[did].add(n)

            verdicts = {}
            for did, fv in conn.execute(
                    "SELECT decision_id, field_verdicts FROM extraction_checks"
                    " WHERE run_id = %s AND decision_id = ANY(%s)"
                    " AND field_verdicts IS NOT NULL", (run_id, ids)):
                verdicts[did] = {v["field"]: v["verdict"] for v in fv}

            for (did, forum, cit_en, cit_fr, cit2_en, name_en, name_fr, ddate,
                 url_en, url_fr, license_, head_en, head_fr, record, model,
                 truncated) in rows:
                cited = []
                for seq, law_id, label, sec_id, lname, lcit in links.get(did, []):
                    src = (record.get("statutes_cited") or [])
                    entry = dict(src[seq]) if seq < len(src) else {}
                    entry.update({
                        "law_resolved": law_id is not None,
                        "law_name": lname, "law_citation": lcit,
                        "section_label": label,
                        "section_resolved": sec_id is not None,
                    })
                    cited.append(entry)
                refs = _para_refs(record)
                unresolved = sorted(refs - paras.get(did, set()))
                judged = verdicts.get(did)

                stats["decisions"] += 1
                if judged:
                    stats["judged"] += 1
                    flagged = "argument_outcomes" in (
                        record.get("low_confidence_fields") or [])
                    key = "flagged" if flagged else "unflagged"
                    ok = judged.get("argument_outcomes") == "supported"
                    unflagged_args[(key, "supported" if ok else "unsupported")] += 1

                out = {
                    "id": did,
                    "forum": forum,
                    "jurisdiction": "federal",
                    "tribunal_division": derive_tribunal_division(
                        forum, cit_en, cit2_en, head_en or head_fr),
                    "citation": {"en": cit_en, "fr": cit_fr},
                    "name": {"en": name_en, "fr": name_fr},
                    "decision_date": ddate.isoformat() if ddate else None,
                    "url": {"en": url_en, "fr": url_fr},
                    **{k: v for k, v in record.items() if k != "statutes_cited"},
                    "statutes_cited": cited,
                    "quality": {
                        "schema_version": SCHEMA_VERSION,
                        "model": model,
                        "truncated_input": truncated,
                        "unresolved_paragraph_refs": unresolved,
                        "judge_verdicts": judged,
                    },
                    "upstream_license": license_,
                }
                fh.write(json.dumps(out, ensure_ascii=False) + "\n")
            print(f"[assemble] {stats['decisions']} decisions written", flush=True)

    summary = {
        "run_id": run_id,
        "generated": date.today().isoformat(),
        "decisions": stats["decisions"],
        "judged_sample": stats["judged"],
        "argument_outcomes_supported_by_flag": {
            f"{k[0]}_{k[1]}": v for k, v in sorted(unflagged_args.items())},
        "output": str(data_file),
    }
    (out_path / "assembly_summary.json").write_text(json.dumps(summary, indent=2))
    return summary
