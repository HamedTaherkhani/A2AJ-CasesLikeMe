"""Structured-outcome extraction over pilot decisions, with self-consistency.

Each decision is extracted `attempts` times; scalar/enum fields that disagree
across attempts are recorded in extraction_checks.consistency so the pilot
report can surface unstable fields.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from jsonschema import Draft202012Validator

from ..config import EXTRACTION_MODEL, MAX_DOC_CHARS, OUTCOME_SCHEMA_PATH, SCHEMA_VERSION
from ..db import connect
from ..llm.client import JSONModelClient
from .prompts import EXTRACTION_SYSTEM, EXTRACTION_USER_TEMPLATE

# Fields compared across attempts for self-consistency.
CONSISTENCY_FIELDS = [
    "case_type", "applicant_role", "winner", "outcome", "remedy_amount_cad",
]
CONSISTENCY_SET_FIELDS = ["remedy_types"]


def load_schema(strip_meta: bool = False) -> dict:
    schema = json.loads(OUTCOME_SCHEMA_PATH.read_text())
    if strip_meta:  # OpenAI strict mode rejects $schema/$id
        schema = {k: v for k, v in schema.items() if not k.startswith("$")}
    return schema


def validate_record(record: dict) -> list[str]:
    """Return jsonschema error messages (empty if valid)."""
    validator = Draft202012Validator(load_schema())
    return [e.message for e in validator.iter_errors(record)]


def build_user_prompt(forum: str, citation: str | None, name: str | None,
                      date: Any, text: str) -> str:
    return EXTRACTION_USER_TEMPLATE.format(
        forum=forum, citation=citation or "unknown", name=name or "unknown",
        date=date or "unknown", text=text[:MAX_DOC_CHARS],
    )


def consistency_report(records: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for field in CONSISTENCY_FIELDS:
        values = [r.get(field) for r in records]
        out[field] = {"agree": len(set(map(str, values))) <= 1, "values": values}
    for field in CONSISTENCY_SET_FIELDS:
        values = [sorted(r.get(field) or []) for r in records]
        out[field] = {"agree": len({tuple(v) for v in values}) <= 1, "values": values}
    return out


def extract_pilot(client: JSONModelClient, *, run_id: str, attempts: int = 2,
                  model: str = EXTRACTION_MODEL, limit: int | None = None,
                  workers: int = 8,
                  decision_ids: list[int] | None = None) -> int:
    """Extract every pilot decision not yet done for this run. Returns count."""
    llm_schema = load_schema(strip_meta=True)
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT d.id, d.forum, d.citation_en, d.citation_fr, d.name_en,
                   d.name_fr, d.decision_date, d.text_en, d.text_fr
            FROM pilot_decisions p JOIN decisions d ON d.id = p.decision_id
            WHERE (SELECT count(*) FROM outcome_extractions e
                   WHERE e.decision_id = d.id AND e.run_id = %s
                     AND e.schema_version = %s) < %s
            ORDER BY d.id
            """,
            (run_id, SCHEMA_VERSION, attempts),
        ).fetchall()
    if decision_ids is not None:
        wanted = set(decision_ids)
        rows = [r for r in rows if r[0] in wanted]
    if limit:
        rows = rows[:limit]

    def process(row) -> int:
        (decision_id, forum, cit_en, cit_fr, name_en, name_fr, date,
         text_en, text_fr) = row
        text = text_en or text_fr
        if not text:
            return decision_id
        user = build_user_prompt(forum, cit_en or cit_fr,
                                 name_en or name_fr, date, text)
        with connect() as conn:
            done_attempts = {r[0] for r in conn.execute(
                "SELECT attempt FROM outcome_extractions WHERE decision_id=%s"
                " AND run_id=%s AND schema_version=%s",
                (decision_id, run_id, SCHEMA_VERSION),
            ).fetchall()}
            for attempt in range(1, attempts + 1):
                if attempt in done_attempts:
                    continue
                comp = client.complete_json(
                    system=EXTRACTION_SYSTEM, user=user,
                    schema_name="structured_outcome", schema=llm_schema,
                    model=model,
                )
                conn.execute(
                    """
                    INSERT INTO outcome_extractions
                        (decision_id, schema_version, model, run_id, attempt,
                         record, prompt_tokens, completion_tokens)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (decision_id, SCHEMA_VERSION, comp.model, run_id, attempt,
                     json.dumps(comp.data), comp.prompt_tokens,
                     comp.completion_tokens),
                )
                conn.commit()
            # Self-consistency across this run's attempts.
            recs = [r[0] for r in conn.execute(
                "SELECT record FROM outcome_extractions WHERE decision_id=%s"
                " AND run_id=%s AND schema_version=%s ORDER BY attempt",
                (decision_id, run_id, SCHEMA_VERSION),
            ).fetchall()]
            if len(recs) >= 2:
                conn.execute(
                    """
                    INSERT INTO extraction_checks
                        (decision_id, schema_version, run_id, consistency)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (decision_id, schema_version, run_id)
                    DO UPDATE SET consistency = EXCLUDED.consistency
                    """,
                    (decision_id, SCHEMA_VERSION, run_id,
                     json.dumps(consistency_report(recs))),
                )
                conn.commit()
        return decision_id

    processed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, row) for row in rows]
        for fut in as_completed(futures):
            decision_id = fut.result()
            processed += 1
            print(f"[extract] decision {decision_id} done "
                  f"({processed}/{len(rows)})", flush=True)
    return processed
