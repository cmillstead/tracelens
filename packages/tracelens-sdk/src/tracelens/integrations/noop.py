"""Minimal scaffolding adapter for exercising `tracelens.instrument("noop")` /
`tracelens.uninstrument("noop")`'s registry and idempotency contract. Not a
real adapter (SPEC_3 §11's real adapters — openai, anthropic, langgraph, ... —
land in S1.6); this module just flips a module-level boolean so tests can
assert `install()`/`uninstall()` toggled it.
"""

from __future__ import annotations

_installed = False


def install() -> None:
    global _installed
    _installed = True


def uninstall() -> None:
    global _installed
    _installed = False


def is_installed() -> bool:
    return _installed
