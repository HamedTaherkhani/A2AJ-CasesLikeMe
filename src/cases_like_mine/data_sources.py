"""Locate A2AJ dataset parquet files, preferring the local Hugging Face cache.

Falls back to downloading just the needed partitions via huggingface_hub.
"""
from __future__ import annotations

from pathlib import Path

CASES_REPO = "a2aj/canadian-case-law"
LAWS_REPO = "a2aj/canadian-laws"

_HF_CACHE = Path.home() / ".cache/huggingface/hub"


def _snapshot_root(repo_id: str) -> Path | None:
    d = _HF_CACHE / f"datasets--{repo_id.replace('/', '--')}" / "snapshots"
    if d.is_dir():
        snaps = sorted(d.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        if snaps:
            return snaps[0]
    return None


def partition_file(repo_id: str, partition: str) -> Path:
    """Path to <partition>/train.parquet, downloading it if not cached."""
    root = _snapshot_root(repo_id)
    if root is not None:
        f = root / partition / "train.parquet"
        if f.exists():
            return f
    from huggingface_hub import hf_hub_download

    return Path(
        hf_hub_download(repo_id, f"{partition}/train.parquet", repo_type="dataset")
    )


def laws_partitions() -> list[str]:
    return [
        "LEGISLATION-FED", "LEGISLATION-BC", "LEGISLATION-ON",
        "REGULATIONS-FED", "REGULATIONS-BC", "REGULATIONS-ON",
    ]
