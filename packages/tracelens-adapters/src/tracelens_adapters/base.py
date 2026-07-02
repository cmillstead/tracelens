"""Adapter authoring contract. Spec: SPEC_3 §11; CLAUDE.md rule 12.

Every adapter subclasses AdapterBase. The base enforces the non-negotiables so
individual adapters CANNOT get them wrong:
  - never raise into the host app (every hook wrapped)
  - RegisterBoundary emitted for every boundary the adapter can see, incl.
    never-called tools (A-R1.7: incremental, source= declared)
  - complete inputs on START (full request post-default-resolution)
  - complete outputs on END (usage, finish_reason, resolved model_snapshot —
    or snapshot_unavailable_reason, A-R1.9)
  - tool_call_id linkage; retrieval score/threshold when accessible
  - streaming: ModelStreamChunk when the host consumes deltas (A-R1.1),
    coalescing <=100ms/4KiB
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("tracelens.adapters")


def never_raise(fn: Callable) -> Callable:
    """Decorator for every adapter hook: swallow-and-warn-once (rule 12)."""
    warned = False

    @functools.wraps(fn)
    def wrapper(*a: Any, **kw: Any) -> Any:
        nonlocal warned
        try:
            return fn(*a, **kw)
        except Exception:  # noqa: BLE001 — deliberate: host safety > our capture
            if not warned:
                logger.warning(
                    "tracelens adapter %s failed; capture degraded", fn.__qualname__, exc_info=True
                )
                warned = True
            return None

    return wrapper


class AdapterBase:
    """Subclass contract:
    name: str                    — e.g. "openai"
    def install(self) -> None    — patch/register (idempotent)
    def uninstall(self) -> None  — restore
    def declare_boundaries(self) -> list  — BoundaryDecl for RegisterBoundary,
        called at install AND on dynamic discovery (A-R1.7 incremental)
    Golden requirement: an examples/<name>_demo app + recorded cassette whose
    emitted event sequence semantically matches examples/golden/<name>.jsonl
    (scripts/golden.py). The verify gate (S2.3+) runs on the bundle form.
    """

    name: str = "base"
    installed: bool = False

    def install(self) -> None:
        raise NotImplementedError("Spec: SPEC_3 §11")

    def uninstall(self) -> None:
        raise NotImplementedError("Spec: SPEC_3 §11")
