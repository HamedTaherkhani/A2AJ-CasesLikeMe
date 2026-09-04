"""Provider-agnostic LLM client for schema-constrained JSON completion.

Only OpenAI is implemented for now; adding a provider means implementing
`JSONModelClient.complete_json` and registering it in `get_client`.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class JSONCompletion:
    data: dict[str, Any]
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None


class JSONModelClient(Protocol):
    def complete_json(self, *, system: str, user: str, schema_name: str,
                      schema: dict, model: str) -> JSONCompletion: ...


class OpenAIClient:
    """Structured outputs via response_format json_schema (strict mode).

    Works against the OpenAI API or any OpenAI-compatible server (e.g. vLLM,
    which implements json_schema response_format via guided decoding).
    """

    MAX_RETRIES = 4

    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 reasoning_effort: str | None = None):
        from openai import OpenAI

        if base_url and not api_key:
            api_key = "not-needed"  # vLLM ignores the key but the SDK requires one
        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self._reasoning_effort = reasoning_effort

    def complete_json(self, *, system: str, user: str, schema_name: str,
                      schema: dict, model: str) -> JSONCompletion:
        from openai import APIStatusError, RateLimitError

        last_exc: Exception | None = None
        for attempt in range(self.MAX_RETRIES):
            try:
                extra = ({"reasoning_effort": self._reasoning_effort}
                         if self._reasoning_effort else {})
                resp = self._client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": schema_name, "strict": True,
                                        "schema": schema},
                    },
                    **extra,
                )
                usage = resp.usage
                return JSONCompletion(
                    data=json.loads(resp.choices[0].message.content),
                    model=resp.model,
                    prompt_tokens=usage.prompt_tokens if usage else None,
                    completion_tokens=usage.completion_tokens if usage else None,
                )
            except (RateLimitError, APIStatusError, json.JSONDecodeError) as exc:
                # Quota exhaustion never resolves by retrying — fail loud and fast.
                if "insufficient_quota" in str(exc) or "credit_balance_exhausted" in str(exc):
                    raise RuntimeError(
                        "OpenAI account has no credits remaining — add credits "
                        "at platform.openai.com/settings/organization/billing"
                    ) from exc
                last_exc = exc
                time.sleep(2 ** attempt * 2)
        raise RuntimeError(
            f"LLM call failed after {self.MAX_RETRIES} retries: {last_exc}"
        ) from last_exc


def get_client(provider: str = "openai") -> JSONModelClient:
    if provider == "openai":
        import os

        from ..config import LLM_BASE_URL, OPENAI_API_KEY

        return OpenAIClient(api_key=OPENAI_API_KEY, base_url=LLM_BASE_URL,
                            reasoning_effort=os.environ.get("CLM_REASONING_EFFORT"))
    raise ValueError(f"Unknown LLM provider: {provider!r}")
