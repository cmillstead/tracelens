"""Pure helpers for LangGraph adapter event naming and field normalization.

Spec: SPEC_3 §11 `langgraph` row; SPEC_2 §7.2/§7.4/§7.6.
"""

from __future__ import annotations

import re
from typing import Any

ROUTER_PREFIX = "langgraph"
STATE_SCOPE_PREFIX = "langgraph"
NODE_PREFIX = "langgraph"

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def node_step_name(node_name: str) -> str:
    return f"{NODE_PREFIX}.{_safe_name(node_name)}"


def router_name(name: str = "conditional") -> str:
    return f"{ROUTER_PREFIX}.{_safe_name(name)}"


def state_scope(scope: str = "checkpointer") -> str:
    return f"{STATE_SCOPE_PREFIX}.{_safe_name(scope)}"


def router_decision_fields(
    *,
    name: str = "conditional",
    state: Any = None,
    chosen: str,
    alternatives: list[Any] | tuple[Any, ...] | None = None,
    scores: dict[str, float] | None = None,
    reason: str = "",
) -> dict[str, Any]:
    score_by_option = scores or {}
    normalized_alternatives = []
    for alternative in alternatives or []:
        option = _option_name(alternative)
        if option:
            normalized_alternatives.append(
                {
                    "option": option,
                    "score": float(score_by_option.get(option, 0.0)),
                }
            )
    if chosen and all(item["option"] != chosen for item in normalized_alternatives):
        normalized_alternatives.insert(
            0,
            {"option": chosen, "score": float(score_by_option.get(chosen, 1.0))},
        )
    elif chosen and chosen not in score_by_option:
        for item in normalized_alternatives:
            if item["option"] == chosen:
                item["score"] = 1.0
                break

    return {
        "boundary_id": f"router:{router_name(name)}",
        "router_name": router_name(name),
        "strategy": "rule",
        "chosen": chosen,
        "chosen_score": float(score_by_option.get(chosen, 1.0 if chosen else 0.0)),
        "alternatives": normalized_alternatives,
        "threshold": 0.0,
        "reason": reason,
        "input": {"state": state},
    }


def checkpoint_fields(
    *,
    scope: str = "checkpointer",
    path: str = "$",
    old: Any = None,
    new: Any = None,
) -> dict[str, Any]:
    return {
        "scope": state_scope(scope),
        "path": path,
        "old": old,
        "new": new,
    }


def _safe_name(name: str) -> str:
    safe = _SAFE.sub("_", str(name)).strip("._-")
    return safe or "unnamed"


def _option_name(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("node", "name", "option"):
            if value.get(key):
                return str(value[key])
    return str(value) if value else ""
