"""Stratified sampling of the 200-decision pilot set.

Allocation reflects both corpus size and Phase-1 priorities: SST 120,
TCC 60, CHRT 20. Deterministic given the seed (hash-ordered ids).
"""
from __future__ import annotations

from ..db import connect

DEFAULT_ALLOCATION = {"SST": 120, "TCC": 60, "CHRT": 20}

_SAMPLE = """
INSERT INTO pilot_decisions (decision_id)
SELECT id FROM decisions
WHERE forum = %(forum)s
  AND (text_en IS NOT NULL OR text_fr IS NOT NULL)
  AND id NOT IN (SELECT decision_id FROM pilot_decisions)
ORDER BY md5(%(seed)s || id::text)
LIMIT %(n)s
"""


def sample_pilot(allocation: dict[str, int] | None = None,
                 seed: str = "clm-pilot-v0.1") -> dict[str, int]:
    allocation = allocation or DEFAULT_ALLOCATION
    results = {}
    with connect() as conn:
        for forum, n in allocation.items():
            cur = conn.execute(_SAMPLE, {"forum": forum, "n": n, "seed": seed})
            results[forum] = cur.rowcount
        conn.commit()
    return results
