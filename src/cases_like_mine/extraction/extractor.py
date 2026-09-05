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
from .derive import (derive_chrt_applicant_role, derive_sst_applicant_role,
                     derive_sst_case_type, derive_tcc_applicant_role,
                     derive_tcc_case_type)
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


def schema_without(schema: dict, fields: set[str]) -> dict:
    """Copy of the schema with the given top-level properties removed, so the
    LLM cannot emit them (they are filled deterministically instead)."""
    out = dict(schema)
    out["properties"] = {k: v for k, v in schema["properties"].items()
                         if k not in fields}
    out["required"] = [f for f in schema["required"] if f not in fields]
    return out


def derived_fields(forum: str, name_en: str | None, name_fr: str | None,
                   text_en: str | None, text_fr: str | None) -> dict[str, str]:
    """Fields resolved from dataset metadata instead of LLM extraction.
    SST: case_type from the header's Collection line, applicant_role from the
    style of cause (100% coverage, ~99% agreement with judged extractions).
    TCC: case_type from the docket code; taxpayer role for IT/GST dockets
    (EI/CPP/OAS appellants vary, so those stay with the LLM).
    CHRT: always a discrimination dispute; complainant unless the Commission
    is first-named. Any field deriving to None falls back to extraction."""
    out: dict[str, str] = {}
    if forum == "SST":
        if ct := derive_sst_case_type(text_en, text_fr):
            out["case_type"] = ct
        if role := derive_sst_applicant_role(name_en, name_fr):
            out["applicant_role"] = role
    elif forum == "TCC":
        if ct := derive_tcc_case_type(None, text_en, text_fr):
            out["case_type"] = ct
        if role := derive_tcc_applicant_role(None, text_en, text_fr):
            out["applicant_role"] = role
    elif forum == "CHRT":
        out["case_type"] = "discrimination"
        out["applicant_role"] = derive_chrt_applicant_role(name_en, name_fr)
    return out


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


_SCOPE_FROM = {
    "pilot": "FROM pilot_decisions p JOIN decisions d ON d.id = p.decision_id",
    "corpus": "FROM decisions d",
}


def extract_pilot(client: JSONModelClient, *, run_id: str, attempts: int = 2,
                  model: str = EXTRACTION_MODEL, limit: int | None = None,
                  workers: int = 8,
                  decision_ids: list[int] | None = None,
                  scope: str = "pilot") -> int:
    """Extract every in-scope decision not yet done for this run. Only ids are
    held in memory; texts are loaded per decision inside the workers, so
    scope='corpus' stays memory-flat over the full dataset."""
    llm_schema = load_schema(strip_meta=True)
    with connect() as conn:
        rows = [r[0] for r in conn.execute(
            f"""
            SELECT d.id {_SCOPE_FROM[scope]}
            WHERE (SELECT count(*) FROM outcome_extractions e
                   WHERE e.decision_id = d.id AND e.run_id = %s
                     AND e.schema_version = %s) < %s
            ORDER BY d.id
            """,
            (run_id, SCHEMA_VERSION, attempts),
        ).fetchall()]
    if decision_ids is not None:
        wanted = set(decision_ids)
        rows = [i for i in rows if i in wanted]
    if limit:
        rows = rows[:limit]

    def attempt_completion(user: str, schema: dict, derived: dict):
        """One extraction call with a single validation-guided retry."""
        comp = client.complete_json(
            system=EXTRACTION_SYSTEM, user=user,
            schema_name="structured_outcome", schema=schema, model=model)
        record = {**comp.data, **derived}
        errors = validate_record(record)
        if errors:
            comp = client.complete_json(
                system=EXTRACTION_SYSTEM,
                user=user + "\n\nYour previous answer failed schema validation "
                            f"with: {'; '.join(errors[:3])}. Produce a corrected "
                            "record that conforms exactly to the schema.",
                schema_name="structured_outcome", schema=schema, model=model)
            record = {**comp.data, **derived}
            errors = validate_record(record)
            if errors:
                raise ValueError(f"invalid after retry: {'; '.join(errors[:3])}")
        return comp, record

    def process_inner(decision_id: int) -> int:
        with connect() as conn:
            (forum, cit_en, cit_fr, name_en, name_fr, date, text_en,
             text_fr) = conn.execute(
                "SELECT forum, citation_en, citation_fr, name_en, name_fr,"
                " decision_date, text_en, text_fr FROM decisions WHERE id=%s",
                (decision_id,)).fetchone()
        text = text_en or text_fr
        if not text:
            return decision_id
        user = build_user_prompt(forum, cit_en or cit_fr,
                                 name_en or name_fr, date, text)
        truncated = len(text) > MAX_DOC_CHARS
        derived = derived_fields(forum, name_en, name_fr, text_en, text_fr)
        schema = schema_without(llm_schema, set(derived)) if derived else llm_schema
        with connect() as conn:
            done_attempts = {r[0] for r in conn.execute(
                "SELECT attempt FROM outcome_extractions WHERE decision_id=%s"
                " AND run_id=%s AND schema_version=%s",
                (decision_id, run_id, SCHEMA_VERSION),
            ).fetchall()}
            for attempt in range(1, attempts + 1):
                if attempt in done_attempts:
                    continue
                comp, record = attempt_completion(user, schema, derived)
                conn.execute(
                    """
                    INSERT INTO outcome_extractions
                        (decision_id, schema_version, model, run_id, attempt,
                         record, prompt_tokens, completion_tokens, truncated)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (decision_id, SCHEMA_VERSION, comp.model, run_id, attempt,
                     json.dumps(record), comp.prompt_tokens,
                     comp.completion_tokens, truncated),
                )
                conn.commit()
            conn.execute(
                "DELETE FROM failed_extractions WHERE decision_id=%s"
                " AND run_id=%s AND stage='extract'", (decision_id, run_id))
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

    def process(decision_id):
        try:
            process_inner(decision_id)
            return decision_id, None
        except Exception as exc:  # log and keep the run alive
            with connect() as conn:
                conn.execute(
                    """
                    INSERT INTO failed_extractions (decision_id, run_id, stage, error)
                    VALUES (%s, %s, 'extract', %s)
                    ON CONFLICT (decision_id, run_id, stage)
                    DO UPDATE SET error = EXCLUDED.error, failed_at = now()
                    """, (decision_id, run_id, str(exc)[:2000]))
                conn.commit()
            return decision_id, str(exc)

    processed = failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, decision_id) for decision_id in rows]
        for fut in as_completed(futures):
            decision_id, error = fut.result()
            processed += 1
            if error:
                failed += 1
                print(f"[extract] decision {decision_id} FAILED: {error[:120]} "
                      f"({processed}/{len(rows)})", flush=True)
            else:
                print(f"[extract] decision {decision_id} done "
                      f"({processed}/{len(rows)})", flush=True)
    if failed:
        print(f"[extract] {failed} decisions failed - logged in "
              f"failed_extractions; re-run the same command to retry them",
              flush=True)
    return processed
