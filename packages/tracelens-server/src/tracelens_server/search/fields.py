"""TQL field whitelist — THE security boundary for search (CLAUDE.md rule 10).

Every searchable field maps to an extraction expression per backend. The compiler
may ONLY reference fields in these maps; values are ALWAYS bound parameters.
Unknown fields -> parse-time TLP-4004 with suggestions. Spec: SPEC_5 §20.
"""

from __future__ import annotations

# trace-level fields -> traces-table column (identical across backends in v1)
TRACE_FIELDS: dict[str, str] = {
    "status": "status",
    "workflow": "workflow_name",
    "env": "env",
    "duration_ms": "duration_ms",
    "cost_usd": "cost_usd",
    "tokens_in": "tokens_in",
    "tokens_out": "tokens_out",
    "started": "started_at",
    "session": "session_id",
    "replay_of": "replay_of",
    "error_count": "error_count",
    "score": "score",
    "band": "band",
    "capture_mode": "capture_mode",
    # tag / model / provider / model_count / boundary need EXISTS subqueries or
    # json membership — see compiler notes in SPEC_5 §20; implement in S1.7.
}

# has(<event_type>, <inner_field> ...) -> (events.body_type, {inner_field: hot column or json path})
EVENT_TYPE_FIELDS: dict[str, tuple[str, dict[str, str]]] = {
    "model_call": (
        "model_response",
        {
            "model": "col:model",
            "provider": "col:provider",
            "status": "col:status",
            "finish_reason": "json:$.modelResponse.finishReason",
            "cost_usd": "col:cost_usd",
        },
    ),
    "tool": ("tool_end", {"status": "col:status", "tool_name": "json:$.toolStart.toolName"}),
    "retrieval": (
        "retrieval_end",
        {
            "post_filter_count": "json:$.retrievalEnd.postFilterCount",
            "threshold": "json:$.retrievalEnd.threshold",
            "status": "col:status",
        },
    ),
    "router": ("router", {"chosen": "json:$.router.chosen", "strategy": "json:$.router.strategy"}),
    "validation": (
        "validation",
        {"passed": "json:$.validation.passed", "validator": "json:$.validation.validator"},
    ),
    "memory": ("memory_op", {"op": "json:$.memoryOp.op", "hit": "json:$.memoryOp.hit"}),
    "cache": ("cache_op", {"hit": "json:$.cacheOp.hit"}),
    "state": ("state_change", {"scope": "json:$.stateChange.scope"}),
    "error": (
        "error",
        {"error_type": "json:$.error.error.type", "handled": "json:$.error.error.handled"},
    ),
    "input": ("input", {"source": "json:$.input.source"}),
    "step": ("step_end", {"status": "col:status"}),
}


def suggest(unknown: str) -> list[str]:
    """Closest known fields for TLP-4004 error details."""
    import difflib

    pool = list(TRACE_FIELDS) + [f for _, m in EVENT_TYPE_FIELDS.values() for f in m]
    return difflib.get_close_matches(unknown, pool, n=3)
