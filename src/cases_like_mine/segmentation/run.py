"""Segment ingested decisions and store spans in decision_segments."""
from __future__ import annotations

from ..db import connect
from .segmenter import segment_text

_FETCH = """
SELECT d.id, d.text_en, d.text_fr
FROM decisions d
WHERE d.id > %s
  AND NOT EXISTS (SELECT 1 FROM decision_segments s WHERE s.decision_id = d.id)
ORDER BY d.id
LIMIT %s
"""

_INSERT = """
INSERT INTO decision_segments
    (decision_id, lang, seq, segment_type, heading, start_char, end_char, method)
VALUES (%s, %s, %s, %s, %s, %s, %s, 'heuristic')
ON CONFLICT (decision_id, lang, seq) DO NOTHING
"""

BATCH = 500


def segment_all() -> int:
    total = 0
    last_id = 0
    with connect() as conn:
        while True:
            rows = conn.execute(_FETCH, (last_id, BATCH)).fetchall()
            if not rows:
                break
            last_id = rows[-1][0]
            inserts = []
            for decision_id, text_en, text_fr in rows:
                for lang, text in (("en", text_en), ("fr", text_fr)):
                    if not text:
                        continue
                    for seg in segment_text(text):
                        inserts.append((decision_id, lang, seg.seq, seg.segment_type,
                                        seg.heading, seg.start_char, seg.end_char))
                total += 1
            with conn.cursor() as cur:
                cur.executemany(_INSERT, inserts)
            conn.commit()
            print(f"[segment] processed {total} decisions", flush=True)
    return total
