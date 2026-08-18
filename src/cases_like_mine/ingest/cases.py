"""Streaming ingestion of a2aj/canadian-case-law partitions into PostgreSQL.

Reads parquet in small batches so memory stays flat; idempotent via source_key.
"""
from __future__ import annotations

import hashlib

import pyarrow.parquet as pq

from ..config import CASE_FORUMS
from ..data_sources import CASES_REPO, partition_file
from ..db import connect

BATCH_SIZE = 200

_COLS = [
    "citation_en", "citation2_en", "name_en", "document_date_en", "url_en",
    "citation_fr", "citation2_fr", "name_fr", "document_date_fr", "url_fr",
    "unofficial_text_en", "unofficial_text_fr", "upstream_license",
]

_INSERT = """
INSERT INTO decisions (forum, source_key, citation_en, citation2_en, name_en,
                       citation_fr, citation2_fr, name_fr, decision_date,
                       url_en, url_fr, text_en, text_fr, upstream_license)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (source_key) DO NOTHING
"""


def source_key(forum: str, *parts: str | None) -> str:
    raw = "|".join([forum, *[p or "" for p in parts]])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def ingest_forum(forum: str) -> int:
    path = partition_file(CASES_REPO, forum)
    pf = pq.ParquetFile(path)
    cols = [c for c in _COLS if c in pf.schema_arrow.names]
    inserted = 0
    with connect() as conn:
        for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=cols):
            d = batch.to_pydict()
            n = batch.num_rows
            get = lambda c: d.get(c, [None] * n)  # noqa: E731
            rows = []
            for i in range(n):
                date_en = get("document_date_en")[i]
                date_fr = get("document_date_fr")[i]
                date = date_en or date_fr
                rows.append((
                    forum,
                    source_key(forum, get("url_en")[i], get("url_fr")[i],
                               get("citation_en")[i], get("citation_fr")[i]),
                    get("citation_en")[i], get("citation2_en")[i], get("name_en")[i],
                    get("citation_fr")[i], get("citation2_fr")[i], get("name_fr")[i],
                    date.date() if hasattr(date, "date") else date,
                    get("url_en")[i], get("url_fr")[i],
                    get("unofficial_text_en")[i], get("unofficial_text_fr")[i],
                    get("upstream_license")[i],
                ))
            with conn.cursor() as cur:
                cur.executemany(_INSERT, rows)
                inserted += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
            conn.commit()
    return inserted


def ingest_all(forums: tuple[str, ...] = CASE_FORUMS) -> dict[str, int]:
    results = {}
    for forum in forums:
        results[forum] = ingest_forum(forum)
        print(f"[ingest:cases] {forum}: {results[forum]} new rows")
    return results
