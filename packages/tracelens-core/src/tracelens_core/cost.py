"""Cost enrichment. Spec: SPEC_3_CAPTURE (SDK computes cost when possible) and
SPEC_4_SERVER_DATA §12 (server enriches at ingest: cost by provider+model_snapshot
from `pricing.json` if missing).

Pure functions only — no network, no filesystem beyond the packaged pricing
table. Unknown models never fabricate a zero cost; they resolve to None so
callers can distinguish "free" (e.g. local ollama/vllm wildcard) from
"unpriced/unknown".
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Any

PricingTable = dict[str, Any]


@lru_cache(maxsize=1)
def load_table() -> PricingTable:
    """Load the packaged provider/model price table (USD per 1M tokens).

    Cached: the packaged resource is immutable for the life of the process.
    """
    raw = resources.files("tracelens_core").joinpath("pricing.json").read_text(encoding="utf-8")
    return json.loads(raw)


def _find_model_entry(provider_table: dict[str, Any], model_snapshot: str) -> dict[str, Any] | None:
    """Exact match, else longest-prefix match, else provider '*' wildcard, else None."""
    if model_snapshot in provider_table and model_snapshot != "*":
        return provider_table[model_snapshot]

    best_key: str | None = None
    for key in provider_table:
        if key == "*":
            continue
        if model_snapshot.startswith(key):
            if best_key is None or len(key) > len(best_key):
                best_key = key
    if best_key is not None:
        return provider_table[best_key]

    if "*" in provider_table:
        return provider_table["*"]

    return None


def compute_cost(
    provider: str,
    model_snapshot: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
    tokens_cached: int = 0,
    overrides: PricingTable | None = None,
) -> float | None:
    """Compute USD cost for a call. Returns None when the model is unpriced/unknown
    (never fabricates 0 cost for an unrecognized model — only an explicit 0-cost
    table entry, e.g. the ollama/vllm wildcards, yields 0.0).

    Resolution order: `overrides` table first, then the packaged table.
    Within a table: exact model key, else longest-prefix match, else provider
    "*" wildcard, else no match (fall through to the next table / None).

    Cached tokens are billed at `cached_input` if present; otherwise they are
    treated as ordinary input tokens.
    """
    entry: dict[str, Any] | None = None

    for table in (overrides, load_table()):
        if not table:
            continue
        provider_table = table.get(provider)
        if not provider_table:
            continue
        entry = _find_model_entry(provider_table, model_snapshot)
        if entry is not None:
            break

    if entry is None:
        return None

    input_rate = entry["input"]
    output_rate = entry["output"]
    cached_rate = entry.get("cached_input", input_rate)

    normal_input_tokens = max(tokens_in - tokens_cached, 0)

    cost = (
        (normal_input_tokens / 1_000_000) * input_rate
        + (tokens_cached / 1_000_000) * cached_rate
        + (tokens_out / 1_000_000) * output_rate
    )
    return cost
