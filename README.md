# Cases Like Mine / Des Causes Comme la Mienne

A free, bilingual (EN/FR) tool for self-represented litigants that searches
Canadian case law by factual analogy, built on the
[a2aj/canadian-case-law](https://huggingface.co/datasets/a2aj/canadian-case-law)
and [a2aj/canadian-laws](https://huggingface.co/datasets/a2aj/canadian-laws)
datasets.

**Status: Phase 1 — data and schema foundations.** This repository currently
contains:

- PostgreSQL (pgvector-ready) schema and migrations
- Streaming ingestion of the Phase-1 forums (SST, CHRT, TCC) and all of
  `canadian-laws`, with section-level statute rows
- Auditable heuristic segmentation of decisions into
  Facts / Procedural History / Reasons / Disposition character spans
- The structured-outcome JSON Schema, currently v0.2
  ([schemas/outcome_schema_v0.2.json](schemas/outcome_schema_v0.2.json));
  v0.1 is kept for the pilot-1 provenance, and the changelog lives in the
  v0.2 schema's top-level description
- A 200-decision pilot extraction pipeline (schema-constrained LLM
  extraction, 2-run self-consistency, LLM-as-judge faithfulness
  verification) and a schema-revision report

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # add your OPENAI_API_KEY
docker compose up -d          # PostgreSQL 17 + pgvector on localhost:5434
```

## Phase-1 pipeline

```bash
clm db-upgrade      # apply migrations
clm ingest-cases    # SST + CHRT + TCC (~26,800 decisions, streamed)
clm ingest-laws     # all 10,850 statutes/regulations + per-section rows
clm segment         # heuristic Facts/History/Reasons/Disposition spans
clm pilot-sample    # stratified 200: SST 120 / TCC 60 / CHRT 20
clm pilot-extract   # 2 extraction runs per decision (needs OPENAI_API_KEY)
clm pilot-verify    # LLM-as-judge field verification
clm pilot-report    # writes reports/pilot_report_<run>.{json,md}
```

The pilot report surfaces the fields whose self-consistency disagreement,
judge-unsupported rate, or catch-all enum usage crosses alert thresholds —
these drive the schema revision that closes Phase 1.

## Notes

- LLM access goes through a small provider-agnostic client
  ([src/cases_like_mine/llm/client.py](src/cases_like_mine/llm/client.py));
  OpenAI is the only implementation for now, with models configured via
  `CLM_EXTRACTION_MODEL` / `CLM_JUDGE_MODEL`.
- Case and law texts are unofficial reproductions; see the
  `upstream_license` column carried on every row.
- Run tests with `pytest`.

## License

MIT (code and schema). The underlying decisions and laws remain subject to
their upstream licences.
