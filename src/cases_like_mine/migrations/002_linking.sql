-- Paragraph anchor index: printed paragraph number -> character span in
-- decisions.text_en/text_fr, so extracted paragraph_refs become clickable.
CREATE TABLE decision_paragraphs (
    decision_id BIGINT NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    lang        TEXT   NOT NULL CHECK (lang IN ('en', 'fr')),
    para_no     INT    NOT NULL,
    start_char  INT    NOT NULL,
    end_char    INT    NOT NULL,
    PRIMARY KEY (decision_id, lang, para_no)
);

-- Resolved statute citations: extracted {act_name, provision} -> laws row and
-- (when the provision names a section) the exact law_sections row.
CREATE TABLE statute_links (
    id             BIGSERIAL PRIMARY KEY,
    decision_id    BIGINT NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    run_id         TEXT   NOT NULL,
    seq            INT    NOT NULL,   -- position in the record's statutes_cited
    act_name       TEXT   NOT NULL,   -- as extracted
    provision      TEXT,              -- as extracted
    law_id         BIGINT REFERENCES laws(id) ON DELETE SET NULL,
    section_label  TEXT,              -- parsed section number, e.g. '29'
    law_section_id BIGINT REFERENCES law_sections(id) ON DELETE SET NULL,
    UNIQUE (decision_id, run_id, seq)
);
CREATE INDEX statute_links_run_idx ON statute_links (run_id);
