"""Aggregate the pilot run into a schema-revision report.

Surfaces exactly what Phase 1 needs to revise the schema: unstable fields
(self-consistency disagreement), unfaithful fields (judge verdicts),
overloaded `other`/`unknown` enum values, and schema-validation failures.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date

from ..config import REPORTS_DIR, SCHEMA_VERSION
from ..db import connect
from ..extraction.extractor import validate_record

ENUM_FIELDS = ["case_type", "applicant_role", "winner", "outcome"]
CATCH_ALL = {"other", "unknown", "unclear"}


def build_report(run_id: str) -> dict:
    with connect() as conn:
        extractions = conn.execute(
            """
            SELECT e.decision_id, d.forum, e.record, e.prompt_tokens,
                   e.completion_tokens
            FROM outcome_extractions e JOIN decisions d ON d.id = e.decision_id
            WHERE e.run_id = %s AND e.schema_version = %s AND e.attempt = 1
            """,
            (run_id, SCHEMA_VERSION),
        ).fetchall()
        checks = conn.execute(
            "SELECT decision_id, field_verdicts, consistency"
            " FROM extraction_checks WHERE run_id = %s AND schema_version = %s",
            (run_id, SCHEMA_VERSION),
        ).fetchall()
        # Mechanical hallucination check: do cited paragraph numbers exist in
        # the decision (per the deterministic anchor index)?
        para_stats = conn.execute(
            """
            WITH refs AS (
                SELECT e.decision_id,
                       (substring(r.ref FROM '^\\s*(\\d+)'))::int AS para_no
                FROM outcome_extractions e
                CROSS JOIN LATERAL (
                    SELECT jsonb_array_elements_text(h->'paragraph_refs') AS ref
                    FROM jsonb_array_elements(e.record->'key_holdings') h
                    UNION ALL
                    SELECT jsonb_array_elements_text(a->'paragraph_refs')
                    FROM jsonb_array_elements(e.record->'argument_outcomes') a
                ) r
                WHERE e.run_id = %s AND e.schema_version = %s AND e.attempt = 1
                  AND r.ref ~ '^\\s*\\d+')
            SELECT count(*),
                   count(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM decision_paragraphs p
                       WHERE p.decision_id = refs.decision_id
                         AND p.para_no = refs.para_no)),
                   count(DISTINCT decision_id) FILTER (WHERE NOT EXISTS (
                       SELECT 1 FROM decision_paragraphs p
                       WHERE p.decision_id = refs.decision_id
                         AND p.para_no = refs.para_no))
            FROM refs
            """,
            (run_id, SCHEMA_VERSION),
        ).fetchone()
        truncated_count = conn.execute(
            "SELECT count(DISTINCT decision_id) FROM outcome_extractions"
            " WHERE run_id = %s AND schema_version = %s AND truncated",
            (run_id, SCHEMA_VERSION),
        ).fetchone()[0]
        failure_count = conn.execute(
            "SELECT count(*) FROM failed_extractions WHERE run_id = %s",
            (run_id,),
        ).fetchone()[0]

    n = len(extractions)
    enum_dist: dict[str, Counter] = defaultdict(Counter)
    low_conf = Counter()
    validation_failures = []
    tokens_in = tokens_out = 0
    remedy_null = 0
    for decision_id, forum, record, p_tok, c_tok in extractions:
        tokens_in += p_tok or 0
        tokens_out += c_tok or 0
        for f in ENUM_FIELDS:
            enum_dist[f][str(record.get(f))] += 1
        for f in record.get("low_confidence_fields") or []:
            low_conf[f] += 1
        if record.get("remedy_amount_cad") is None:
            remedy_null += 1
        errors = validate_record(record)
        if errors:
            validation_failures.append({"decision_id": decision_id,
                                        "errors": errors[:5]})

    verdict_counts: dict[str, Counter] = defaultdict(Counter)
    disagree = Counter()
    n_consistency = n_judged = 0
    for decision_id, field_verdicts, consistency in checks:
        if field_verdicts:
            n_judged += 1
            for v in field_verdicts:
                verdict_counts[v["field"]][v["verdict"]] += 1
        if consistency:
            n_consistency += 1
            for field, res in consistency.items():
                if not res.get("agree"):
                    disagree[field] += 1

    def pct(x: int, d: int) -> float:
        return round(100 * x / d, 1) if d else 0.0

    problem_fields = sorted(
        {f for f, c in disagree.items() if pct(c, n_consistency) > 15}
        | {f for f, vc in verdict_counts.items()
           if pct(vc["contradicted"] + vc["not_found_in_text"], sum(vc.values())) > 15}
        | {f for f, dist in enum_dist.items()
           if pct(sum(c for v, c in dist.items() if v in CATCH_ALL), n) > 25}
    )

    return {
        "run_id": run_id,
        "schema_version": SCHEMA_VERSION,
        "generated": date.today().isoformat(),
        "decisions_extracted": n,
        "decisions_judged": n_judged,
        "decisions_with_consistency": n_consistency,
        "tokens": {"prompt": tokens_in, "completion": tokens_out},
        "enum_distributions": {f: dict(c.most_common()) for f, c in enum_dist.items()},
        "low_confidence_field_counts": dict(low_conf.most_common()),
        "remedy_amount_null_pct": pct(remedy_null, n),
        "paragraph_refs": {
            "total": para_stats[0],
            "resolved": para_stats[1],
            "resolution_pct": pct(para_stats[1], para_stats[0]),
            "decisions_with_unresolved": para_stats[2],
        },
        "truncated_decisions": truncated_count,
        "unrecovered_failures": failure_count,
        "schema_validation_failures": validation_failures,
        "consistency_disagreement_pct": {
            f: pct(c, n_consistency) for f, c in disagree.most_common()},
        "judge_verdicts": {f: dict(c) for f, c in verdict_counts.items()},
        "fields_needing_schema_attention": problem_fields,
    }


def write_report(run_id: str) -> tuple[str, str]:
    report = build_report(run_id)
    REPORTS_DIR.mkdir(exist_ok=True)
    json_path = REPORTS_DIR / f"pilot_report_{run_id}.json"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    lines = [
        f"# Pilot report — run `{run_id}` (schema v{report['schema_version']})",
        "",
        f"Generated {report['generated']}. "
        f"{report['decisions_extracted']} decisions extracted, "
        f"{report['decisions_judged']} judged, "
        f"{report['decisions_with_consistency']} with self-consistency.",
        "",
        f"Token usage: {report['tokens']['prompt']:,} prompt / "
        f"{report['tokens']['completion']:,} completion.",
        "",
        f"Paragraph refs resolving to a real paragraph: "
        f"{report['paragraph_refs']['resolved']:,}/"
        f"{report['paragraph_refs']['total']:,} "
        f"({report['paragraph_refs']['resolution_pct']}%); "
        f"{report['paragraph_refs']['decisions_with_unresolved']} decisions "
        f"cite a nonexistent paragraph. "
        f"{report['truncated_decisions']} decisions truncated at the char cap; "
        f"{report['unrecovered_failures']} unrecovered failures.",
        "",
        "## Fields needing schema attention",
        "",
    ]
    if report["fields_needing_schema_attention"]:
        lines += [f"- **{f}**" for f in report["fields_needing_schema_attention"]]
    else:
        lines.append("None crossed the alert thresholds.")
    lines += ["", "## Self-consistency disagreement (% of decisions)", ""]
    for f, p in report["consistency_disagreement_pct"].items():
        lines.append(f"- {f}: {p}%")
    lines += ["", "## Judge verdicts by field", ""]
    for f, counts in report["judge_verdicts"].items():
        total = sum(counts.values())
        bad = counts.get("contradicted", 0) + counts.get("not_found_in_text", 0)
        lines.append(f"- {f}: {counts} — unsupported "
                     f"{round(100 * bad / total, 1) if total else 0}%")
    lines += ["", "## Enum value distributions", ""]
    for f, dist in report["enum_distributions"].items():
        lines.append(f"- {f}: {dist}")
    md_path = REPORTS_DIR / f"pilot_report_{run_id}.md"
    md_path.write_text("\n".join(lines) + "\n")
    return str(json_path), str(md_path)
