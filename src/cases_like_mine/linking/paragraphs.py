"""Paragraph anchor index: map printed paragraph numbers to character spans.

Decisions number their paragraphs "[1] ... [2] ...". We scan for bracketed
numbers and keep only a monotonically increasing sequence starting at 1, which
filters out quoted paragraph references to other cases, years, and stray
bracketed numerals. Each anchor spans from its marker to the next accepted
marker (or end of text).
"""
from __future__ import annotations

import re

from ..db import connect

_MARKER = re.compile(r"\[(\d{1,4})\]")

# A paragraph counter may restart (e.g. reasons followed by a separate order);
# allow a restart at 1, and allow small forward gaps (missing/garbled markers).
MAX_GAP = 3


def anchor_paragraphs(text: str) -> dict[int, tuple[int, int]]:
    """Return {paragraph_number: (start_char, end_char)}. On numbering
    restarts, later occurrences do not overwrite earlier anchors."""
    accepted: list[tuple[int, int]] = []  # (para_no, start)
    expected = 1
    for m in _MARKER.finditer(text):
        n = int(m.group(1))
        if n == expected or (expected > 1 and expected < n <= expected + MAX_GAP):
            accepted.append((n, m.start()))
            expected = n + 1
        elif n == 1 and expected > 1:  # numbering restart
            accepted.append((n, m.start()))
            expected = 2
    anchors: dict[int, tuple[int, int]] = {}
    for i, (n, start) in enumerate(accepted):
        end = accepted[i + 1][1] if i + 1 < len(accepted) else len(text)
        anchors.setdefault(n, (start, end))
    return anchors


_FETCH = """
SELECT d.id, d.text_en, d.text_fr FROM decisions d
WHERE d.id > %s
  AND NOT EXISTS (SELECT 1 FROM decision_paragraphs p WHERE p.decision_id = d.id)
ORDER BY d.id LIMIT %s
"""

_INSERT = """
INSERT INTO decision_paragraphs (decision_id, lang, para_no, start_char, end_char)
VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
"""


def index_all(batch: int = 500) -> int:
    """Anchor every not-yet-indexed decision. Returns decisions processed."""
    total = 0
    last_id = 0
    with connect() as conn:
        while True:
            rows = conn.execute(_FETCH, (last_id, batch)).fetchall()
            if not rows:
                break
            last_id = rows[-1][0]
            inserts = []
            for decision_id, text_en, text_fr in rows:
                for lang, text in (("en", text_en), ("fr", text_fr)):
                    if not text:
                        continue
                    for n, (start, end) in anchor_paragraphs(text).items():
                        inserts.append((decision_id, lang, n, start, end))
                total += 1
            with conn.cursor() as cur:
                cur.executemany(_INSERT, inserts)
            conn.commit()
            print(f"[paragraphs] processed {total} decisions", flush=True)
    return total
