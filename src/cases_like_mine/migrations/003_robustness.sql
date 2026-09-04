-- Per-decision failure log so one bad decision never aborts a long run.
-- Re-running the extract/verify command retries these automatically (they
-- have no stored record, so the resume query picks them up).
CREATE TABLE failed_extractions (
    decision_id BIGINT NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    run_id      TEXT   NOT NULL,
    stage       TEXT   NOT NULL CHECK (stage IN ('extract', 'verify')),
    error       TEXT   NOT NULL,
    failed_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (decision_id, run_id, stage)
);

-- Whether the decision text sent to the LLM was cut at MAX_DOC_CHARS.
ALTER TABLE outcome_extractions ADD COLUMN truncated BOOLEAN NOT NULL DEFAULT false;
