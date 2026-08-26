"""Central configuration, loaded from environment / .env."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root (walk up from this file) or CWD.
_here = Path(__file__).resolve()
for candidate in (_here.parents[2] / ".env", Path.cwd() / ".env"):
    if candidate.exists():
        load_dotenv(candidate, override=False)
        break

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://clm:clm@localhost:5434/clm")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
# Any OpenAI-compatible endpoint (e.g. a vLLM server). None = the real OpenAI API.
LLM_BASE_URL = os.environ.get("CLM_LLM_BASE_URL")
EXTRACTION_MODEL = os.environ.get("CLM_EXTRACTION_MODEL", "gpt-5-mini")
JUDGE_MODEL = os.environ.get("CLM_JUDGE_MODEL", "gpt-5-mini")

# Phase 1 in-scope forums (partition names in a2aj/canadian-case-law).
CASE_FORUMS = ("SST", "CHRT", "TCC")

# Decision text passed to the LLM is capped at this many characters.
MAX_DOC_CHARS = 250_000

SCHEMA_VERSION = "0.3"
SCHEMAS_DIR = _here.parents[2] / "schemas"
OUTCOME_SCHEMA_PATH = SCHEMAS_DIR / f"outcome_schema_v{SCHEMA_VERSION}.json"
REPORTS_DIR = _here.parents[2] / "reports"
