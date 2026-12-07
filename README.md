# Cases Like Mine / Des Causes Comme la Mienne

A free, bilingual (EN/FR) tool for self-represented litigants that searches
Canadian case law by factual analogy, built on the
[a2aj/canadian-case-law](https://huggingface.co/datasets/a2aj/canadian-case-law)
and [a2aj/canadian-laws](https://huggingface.co/datasets/a2aj/canadian-laws)
datasets.

## Dataset

The structured-outcome dataset produced by this repository is published on
Hugging Face:
**[HamedTH/cases-like-mine](https://huggingface.co/datasets/HamedTH/cases-like-mine)**

It holds one record for each of 26,787 decisions of the Social Security
Tribunal (SST), the Tax Court of Canada (TCC) and the Canadian Human Rights
Tribunal (CHRT): who brought the case, who won, the disposition, remedies,
key holdings and argument outcomes with paragraph references, statutes cited
(linked to `a2aj/canadian-laws`), and how each side was represented.

```python
from datasets import load_dataset

ds = load_dataset("HamedTH/cases-like-mine", split="train")
```

Field and value definitions are in the dataset card and in
[schemas/outcome_schema_v0.3.json](schemas/outcome_schema_v0.3.json).

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Data and schema foundations | Done |
| 2 | Structured dataset | Done — dataset release v0.1 (schema v0.3) |
| 3 | Retrieval and answer generation | Next |
| 4 | Public web application and beta | Planned |
| 5 | Hardening, documentation, handover | Planned |

## What is in this repository

- PostgreSQL (pgvector-ready) schema and migrations
- Streaming ingestion of SST, CHRT and TCC decisions and all of
  `canadian-laws`, with section-level statute rows
- Heuristic segmentation of decisions into
  Facts / Procedural History / Reasons / Disposition character spans
- The structured-outcome JSON Schema
  ([v0.3](schemas/outcome_schema_v0.3.json); v0.1 and v0.2 are kept for
  provenance, with the changelog in each schema's top-level description)
- Deterministic derivation of `tribunal_division`, `case_type` and
  `applicant_role` from citations and decision headers
  ([derive.py](src/cases_like_mine/extraction/derive.py))
- Schema-constrained LLM extraction of the remaining fields
  ([prompts.py](src/cases_like_mine/extraction/prompts.py),
  [extractor.py](src/cases_like_mine/extraction/extractor.py)), with an
  LLM-as-judge verifier and a per-run report
- Linking: a paragraph-number index for checking paragraph references, and
  a resolver from cited statutes to `canadian-laws` rows
  ([linking/](src/cases_like_mine/linking/))
- Dataset assembly into JSONL
  ([assembly.py](src/cases_like_mine/assembly.py))

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # set the LLM endpoint, key and model names
docker compose up -d          # PostgreSQL 17 + pgvector on localhost:5434
```

Any OpenAI-compatible endpoint works. Leave `CLM_LLM_BASE_URL` unset to use
the OpenAI API, or point it at a self-hosted server such as vLLM. Models are
set with `CLM_EXTRACTION_MODEL` and `CLM_JUDGE_MODEL`. The published dataset
was extracted with `gpt-oss-120b` served by vLLM.

## Pipeline

Ingestion and preparation:

```bash
clm db-upgrade         # apply migrations
clm ingest-cases       # SST + CHRT + TCC (~26,800 decisions, streamed)
clm ingest-laws        # all statutes/regulations + per-section rows
clm segment            # heuristic Facts/History/Reasons/Disposition spans
clm index-paragraphs   # paragraph-number -> character-span index
```

Pilot (200 decisions, used to revise the schema):

```bash
clm pilot-sample                      # stratified 200: SST 120 / TCC 60 / CHRT 20
clm pilot-extract --run-id pilot-1    # 2 extraction runs per decision
clm pilot-verify  --run-id pilot-1    # LLM-as-judge field verification
clm pilot-report  --run-id pilot-1    # writes reports/pilot_report_<run>.{json,md}
```

Full corpus and dataset assembly:

```bash
clm pilot-extract --run-id phase2 --scope corpus --attempts 1 --workers 40
clm link-statutes --run-id phase2     # resolve statutes_cited to laws/sections
clm assemble      --run-id phase2     # writes dist/cases_like_mine_outcomes_v0.3.jsonl
```

Re-running an extraction command retries any decisions that failed.

## Notes

- Case and law texts are unofficial reproductions; see the
  `upstream_license` column carried on every row.
- Run tests with `pytest`.

## License

MIT (code and schema). The underlying decisions and laws remain subject to
their upstream licences.
