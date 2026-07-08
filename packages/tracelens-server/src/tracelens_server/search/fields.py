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

# has(<event_type>, <inner_field> ...) -> (events.body_type, {inner_field: hot column})
#
# S1 hardening rule: advertise only fields backed by current SQLite hot
# columns. The events.body column stores serialized Event protos, not JSON, so
# json_extract-style body paths are intentionally deferred until S1.7 adds a
# real projection/compiler layer.
EVENT_TYPE_FIELDS: dict[str, tuple[str, dict[str, str]]] = {
    "model_call": (
        "model_response",
        {
            "model": "col:model",
            "status": "col:status",
            "cost_usd": "col:metrics_cost_usd",
            "finish_reason": "col:finish_reason",
        },
    ),
    "model_request": ("model_request", {"provider": "col:provider"}),
    "tool": ("tool_end", {"status": "col:status"}),
    "retrieval": (
        "retrieval_end",
        {
            "status": "col:status",
            "post_filter_count": "col:retrieval_post_filter_count",
            "threshold": "col:retrieval_threshold",
        },
    ),
    "router": ("router", {"chosen": "col:router_chosen"}),
    "validation": (
        "validation",
        {
            "passed": "col:validation_passed",
            "validator": "col:validation_validator",
        },
    ),
    "memory": ("memory_op", {}),
    "cache": ("cache_op", {}),
    "state": ("state_change", {}),
    "error": ("error", {}),
    "input": ("input", {}),
    "step": ("step_end", {"status": "col:status"}),
}

DEFERRED_EVENT_FIELDS: dict[str, tuple[str, ...]] = {
    "model_call": ("provider",),
    "tool": ("tool_name",),
    "router": ("strategy",),
    "memory": ("op", "hit"),
    "cache": ("hit",),
    "state": ("scope",),
    "error": ("error_type", "handled"),
    "input": ("source",),
}


def suggest(unknown: str) -> list[str]:
    """Closest known fields for TLP-4004 error details."""
    import difflib

    pool = list(TRACE_FIELDS) + [f for _, m in EVENT_TYPE_FIELDS.values() for f in m]
    return difflib.get_close_matches(unknown, pool, n=3)
