"""LLM-as-judge faithfulness verification of extracted records."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed

from ..config import JUDGE_MODEL, MAX_DOC_CHARS, SCHEMA_VERSION
from ..db import connect
from ..llm.client import JSONModelClient
from .prompts import JUDGE_SCHEMA, JUDGE_SYSTEM, JUDGE_USER_TEMPLATE


def verify_pilot(client: JSONModelClient, *, run_id: str,
                 model: str = JUDGE_MODEL, limit: int | None = None,
                 workers: int = 8) -> int:
    """Judge attempt-1 records for pilot decisions lacking field_verdicts."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT d.id, d.text_en, d.text_fr, e.record
            FROM pilot_decisions p
            JOIN decisions d ON d.id = p.decision_id
            JOIN outcome_extractions e ON e.decision_id = d.id
                AND e.run_id = %s AND e.schema_version = %s AND e.attempt = 1
            LEFT JOIN extraction_checks c ON c.decision_id = d.id
                AND c.run_id = %s AND c.schema_version = %s
            WHERE c.field_verdicts IS NULL
            ORDER BY d.id
            """,
            (run_id, SCHEMA_VERSION, run_id, SCHEMA_VERSION),
        ).fetchall()
    if limit:
        rows = rows[:limit]

    def process_inner(row) -> None:
        decision_id, text_en, text_fr, record = row
        text = text_en or text_fr
        if not text:
            return
        user = JUDGE_USER_TEMPLATE.format(
            text=text[:MAX_DOC_CHARS],
            record_json=json.dumps(record, ensure_ascii=False, indent=2),
        )
        comp = client.complete_json(
            system=JUDGE_SYSTEM, user=user,
            schema_name="field_verdicts", schema=JUDGE_SCHEMA, model=model,
        )
        with connect() as conn:
            conn.execute(
                """
                INSERT INTO extraction_checks
                    (decision_id, schema_version, run_id, judge_model, field_verdicts)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (decision_id, schema_version, run_id)
                DO UPDATE SET judge_model = EXCLUDED.judge_model,
                              field_verdicts = EXCLUDED.field_verdicts
                """,
                (decision_id, SCHEMA_VERSION, run_id, comp.model,
                 json.dumps(comp.data["field_verdicts"])),
            )
            conn.execute(
                "DELETE FROM failed_extractions WHERE decision_id=%s"
                " AND run_id=%s AND stage='verify'", (decision_id, run_id))
            conn.commit()

    def process(row):
        decision_id = row[0]
        try:
            process_inner(row)
            return decision_id, None
        except Exception as exc:  # log and keep the run alive
            with connect() as conn:
                conn.execute(
                    """
                    INSERT INTO failed_extractions (decision_id, run_id, stage, error)
                    VALUES (%s, %s, 'verify', %s)
                    ON CONFLICT (decision_id, run_id, stage)
                    DO UPDATE SET error = EXCLUDED.error, failed_at = now()
                    """, (decision_id, run_id, str(exc)[:2000]))
                conn.commit()
            return decision_id, str(exc)

    processed = failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, row) for row in rows]
        for fut in as_completed(futures):
            decision_id, error = fut.result()
            processed += 1
            state = f"FAILED: {error[:120]}" if error else "judged"
            failed += bool(error)
            print(f"[verify] decision {decision_id} {state} "
                  f"({processed}/{len(rows)})", flush=True)
    if failed:
        print(f"[verify] {failed} decisions failed - logged in "
              f"failed_extractions; re-run the same command to retry them",
              flush=True)
    return processed
