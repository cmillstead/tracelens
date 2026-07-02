"""TraceLens SDK public API. Spec: SPEC_3 §9.1 (complete surface — implement THAT,
don't invent). Binding: SDK never crashes or blocks the host app (CLAUDE.md rule 12).

S1.3 implements: init, workflow, step, typed helpers, emit, prompt (provenance),
state, now/random/uuid4 capture, wrap_memory (COFR), retroactive record buffer,
transports, context propagation, instrument()/uninstrument().
"""

from __future__ import annotations

__version__ = "0.1.0"


def init(**config: object) -> None:
    """Spec: SPEC_3 §9.1 signature + §9.5 config resolution order."""
    raise NotImplementedError("S1.3")


def workflow(name: str, **kwargs: object):
    raise NotImplementedError("S1.3")


def step(name: str, **kwargs: object):
    raise NotImplementedError("S1.3")


def prompt(template: str, **variables: object) -> str:
    """Renders AND records per-variable provenance refs (SPEC_2 §7.4). The reason
    edit propagation is sound instead of string-matching. Do not ship a render-only
    version."""
    raise NotImplementedError("S1.3")
