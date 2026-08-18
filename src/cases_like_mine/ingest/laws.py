"""Streaming ingestion of a2aj/canadian-laws (all partitions) into PostgreSQL.

Section texts come pre-segmented in unofficial_sections_en/fr as a JSON object
mapping section label -> text; we store them row-per-section for exact
section-level statute linking.
"""
from __future__ import annotations

import json

import pyarrow.parquet as pq

from ..data_sources import LAWS_REPO, laws_partitions, partition_file
from ..db import connect
from .cases import source_key

BATCH_SIZE = 50

_COLS = [
    "citation_en", "citation2_en", "name_en", "document_date_en", "source_url_en",
    "citation_fr", "citation2_fr", "name_fr", "document_date_fr", "source_url_fr",
    "unofficial_text_en", "unofficial_text_fr",
    "unofficial_sections_en", "unofficial_sections_fr", "upstream_license",
]

_INSERT_LAW = """
INSERT INTO laws (partition, jurisdiction, doc_type, source_key,
                  citation_en, citation2_en, name_en,
                  citation_fr, citation2_fr, name_fr,
                  document_date, source_url_en, source_url_fr,
                  text_en, text_fr, upstream_license)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (source_key) DO NOTHING
RETURNING id
"""

_INSERT_SECTION = """
INSERT INTO law_sections (law_id, lang, section_label, seq, text)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (law_id, lang, seq) DO NOTHING
"""

_JURISDICTION = {"FED": "federal", "BC": "bc", "ON": "on"}


def _parse_partition(partition: str) -> tuple[str, str]:
    kind, _, region = partition.partition("-")
    doc_type = "statute" if kind == "LEGISLATION" else "regulation"
    return _JURISDICTION[region], doc_type


def _section_rows(law_id: int, lang: str, raw: str | None) -> list[tuple]:
    if not raw:
        return []
    try:
        sections = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(sections, dict):
        return []
    return [
        (law_id, lang, label, seq, text)
        for seq, (label, text) in enumerate(sections.items())
        if text
    ]


def ingest_partition(partition: str) -> int:
    jurisdiction, doc_type = _parse_partition(partition)
    path = partition_file(LAWS_REPO, partition)
    pf = pq.ParquetFile(path)
    cols = [c for c in _COLS if c in pf.schema_arrow.names]
    inserted = 0
    with connect() as conn:
        for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=cols):
            d = batch.to_pydict()
            n = batch.num_rows
            get = lambda c: d.get(c, [None] * n)  # noqa: E731
            for i in range(n):
                date = get("document_date_en")[i] or get("document_date_fr")[i]
                key = source_key(partition, get("source_url_en")[i],
                                 get("source_url_fr")[i], get("citation_en")[i],
                                 get("citation_fr")[i])
                row = conn.execute(_INSERT_LAW, (
                    partition, jurisdiction, doc_type, key,
                    get("citation_en")[i], get("citation2_en")[i], get("name_en")[i],
                    get("citation_fr")[i], get("citation2_fr")[i], get("name_fr")[i],
                    date.date() if hasattr(date, "date") else date,
                    get("source_url_en")[i], get("source_url_fr")[i],
                    get("unofficial_text_en")[i], get("unofficial_text_fr")[i],
                    get("upstream_license")[i],
                )).fetchone()
                if row is None:  # already ingested
                    continue
                law_id = row[0]
                inserted += 1
                sec_rows = (_section_rows(law_id, "en", get("unofficial_sections_en")[i])
                            + _section_rows(law_id, "fr", get("unofficial_sections_fr")[i]))
                if sec_rows:
                    with conn.cursor() as cur:
                        cur.executemany(_INSERT_SECTION, sec_rows)
            conn.commit()
    return inserted


def ingest_all() -> dict[str, int]:
    results = {}
    for partition in laws_partitions():
        results[partition] = ingest_partition(partition)
        print(f"[ingest:laws] {partition}: {results[partition]} new rows")
    return results
