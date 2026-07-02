"""events.py: envelope construction. Spec: SPEC_2 §7.1, §7.5."""

from __future__ import annotations

import pytest
from tracelens import context
from tracelens.config import Config
from tracelens.events import EventTooLarge, InvalidProjectId, make_event
from tracelens_core.generated.tlp.v2 import tlp_pb2


def _config(**overrides) -> Config:
    overrides.setdefault("project", "checkout-agent")
    return Config(**overrides)


def test_make_event_fills_envelope_from_context_and_config():
    token = context.push_span()
    try:
        body = tlp_pb2.StepStart(call=tlp_pb2.BoundaryCall(boundary_id="step:test"))
        evt = make_event(
            "step_start",
            body,
            config=_config(),
            phase="start",
            determinism="deterministic",
            effect="pure",
        )
        ctx = context.get_context()
        assert evt.trace_id == ctx.trace_id
        assert evt.span_id == ctx.current_span_id
        assert evt.actor_id == context.DEFAULT_ACTOR
        assert evt.project_id == "checkout-agent"
        assert evt.phase == tlp_pb2.START
        assert evt.determinism == tlp_pb2.DETERMINISTIC
        assert evt.effect == tlp_pb2.PURE
        assert evt.capture_mode == tlp_pb2.OBSERVE  # config.mode default is "observe"
        assert evt.HasField("wall_time")
        assert evt.lamport > 0
        assert evt.seq > 0
        assert evt.WhichOneof("body") == "step_start"
        assert evt.sdk.lang == "python"
    finally:
        context.pop_span(token)


def test_make_event_defaults_are_failsafe_unspecified():
    body = tlp_pb2.Log(level="info", message="hi")
    evt = make_event("log", body, config=_config())
    # Fail-safe typing (CLAUDE.md rule 5): default determinism/effect are the
    # UNSPECIFIED zero-values, which downstream scoring treats as worst-case.
    assert evt.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
    assert evt.effect == tlp_pb2.EFFECT_UNSPECIFIED


def test_make_event_rejects_invalid_project_id():
    body = tlp_pb2.Log(level="info", message="hi")
    with pytest.raises(InvalidProjectId):
        make_event("log", body, config=_config(project="Not_Valid!"))


def test_make_event_lamport_monotonic_across_calls():
    body = tlp_pb2.Log(level="info", message="hi")
    evt1 = make_event("log", body, config=_config())
    evt2 = make_event("log", body, config=_config())
    assert evt2.lamport > evt1.lamport


def test_make_event_seq_is_per_actor_monotonic():
    body = tlp_pb2.Log(level="info", message="hi")
    token = context.set_actor("actor-events-test")
    try:
        evt1 = make_event("log", body, config=_config())
        evt2 = make_event("log", body, config=_config())
        assert evt2.seq == evt1.seq + 1
        assert evt1.actor_id == "actor-events-test"
    finally:
        context.reset_context(token)


def test_make_event_backstop_raises_event_too_large():
    # A value nowhere near the CAS threshold path here -- just prove the
    # backstop triggers when the fully-built Event exceeds the wire limit.
    huge_message = "x" * (2 * 1024 * 1024)
    body = tlp_pb2.Log(level="info", message=huge_message)
    with pytest.raises(EventTooLarge) as exc_info:
        make_event("log", body, config=_config())
    assert exc_info.value.size_bytes > 1024 * 1024


def test_make_event_attributes_are_capped_and_truncated():
    body = tlp_pb2.Log(level="info", message="hi")
    attrs = {f"k{i}": "v" for i in range(100)}
    attrs["long"] = "y" * 5000
    evt = make_event("log", body, config=_config(), attributes=attrs)
    assert len(evt.attributes) <= 64
    assert len(evt.attributes["long"].s) <= 4096
