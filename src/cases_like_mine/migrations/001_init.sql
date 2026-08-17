CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE decisions (
    id              BIGSERIAL PRIMARY KEY,
    forum           TEXT NOT NULL,          -- SST | CHRT | TCC
    source_key      TEXT NOT NULL UNIQUE,   -- sha1 over forum+urls+citations, for idempotent re-ingest
    citation_en     TEXT,
    citation2_en    TEXT,
    name_en         TEXT,
    citation_fr     TEXT,
    citation2_fr    TEXT,
    name_fr         TEXT,
    decision_date   DATE,
    url_en          TEXT,
    url_fr          TEXT,
    text_en         TEXT,
    text_fr         TEXT,
    upstream_license TEXT,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX decisions_forum_idx ON decisions (forum);
CREATE INDEX decisions_date_idx ON decisions (decision_date);

-- Auditable segmentation: offsets into decisions.text_en / text_fr.
CREATE TABLE decision_segments (
    id           BIGSERIAL PRIMARY KEY,
    decision_id  BIGINT NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    lang         TEXT NOT NULL CHECK (lang IN ('en', 'fr')),
    seq          INT  NOT NULL,
    segment_type TEXT NOT NULL CHECK (segment_type IN
        ('header', 'facts', 'procedural_history', 'reasons', 'disposition', 'other')),
    heading      TEXT,
    start_char   INT NOT NULL,
    end_char     INT NOT NULL,
    method       TEXT NOT NULL DEFAULT 'heuristic',  -- heuristic | llm
    UNIQUE (decision_id, lang, seq)
);
CREATE INDEX decision_segments_decision_idx ON decision_segments (decision_id);

CREATE TABLE laws (
    id              BIGSERIAL PRIMARY KEY,
    partition       TEXT NOT NULL,          -- e.g. LEGISLATION-FED
    jurisdiction    TEXT NOT NULL,          -- federal | bc | on
    doc_type        TEXT NOT NULL,          -- statute | regulation
    source_key      TEXT NOT NULL UNIQUE,
    citation_en     TEXT,
    citation2_en    TEXT,
    name_en         TEXT,
    citation_fr     TEXT,
    citation2_fr    TEXT,
    name_fr         TEXT,
    document_date   DATE,
    source_url_en   TEXT,
    source_url_fr   TEXT,
    text_en         TEXT,
    text_fr         TEXT,
    upstream_license TEXT,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX laws_jurisdiction_idx ON laws (jurisdiction);

CREATE TABLE law_sections (
    id            BIGSERIAL PRIMARY KEY,
    law_id        BIGINT NOT NULL REFERENCES laws(id) ON DELETE CASCADE,
    lang          TEXT NOT NULL CHECK (lang IN ('en', 'fr')),
    section_label TEXT NOT NULL,
    seq           INT  NOT NULL,
    text          TEXT NOT NULL,
    UNIQUE (law_id, lang, seq)
);
CREATE INDEX law_sections_law_idx ON law_sections (law_id);

-- Pilot sample membership.
CREATE TABLE pilot_decisions (
    decision_id BIGINT PRIMARY KEY REFERENCES decisions(id) ON DELETE CASCADE,
    sampled_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per extraction attempt (self-consistency uses several per decision).
CREATE TABLE outcome_extractions (
    id             BIGSERIAL PRIMARY KEY,
    decision_id    BIGINT NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    schema_version TEXT NOT NULL,
    model          TEXT NOT NULL,
    run_id         TEXT NOT NULL,
    attempt        INT  NOT NULL,
    record         JSONB NOT NULL,
    prompt_tokens  INT,
    completion_tokens INT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (decision_id, schema_version, run_id, attempt)
);

-- Faithfulness (LLM-as-judge) + self-consistency results per decision per run.
CREATE TABLE extraction_checks (
    id             BIGSERIAL PRIMARY KEY,
    decision_id    BIGINT NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    schema_version TEXT NOT NULL,
    run_id         TEXT NOT NULL,
    judge_model    TEXT,
    field_verdicts JSONB,   -- [{field, verdict, note}]
    consistency    JSONB,   -- {field: {agree: bool, values: [...]}}
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (decision_id, schema_version, run_id)
);
