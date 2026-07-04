"""tracelens.workflow()/step() + typed helpers: full event-sequence round-trip
through a recording fake transport. Spec: SPEC_3 §9.1 (public surface), SPEC_2
§7.2 (boundary body fields + default determinism/effect), §7.6 (checkpoints).
"""

from __future__ import annotations

import asyncio
import threading

import pytest
import tracelens
from google.protobuf.json_format import MessageToDict
from tracelens.client import Client
from tracelens.config import Config
from tracelens_core.generated.tlp.v2 import tlp_pb2


class RecordingTransport:
    def __init__(self) -> None:
        self.batches: list[list[tlp_pb2.Event]] = []
        self._lock = threading.Lock()

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        with self._lock:
            self.batches.append(list(batch))

    def events(self) -> list[tlp_pb2.Event]:
        with self._lock:
            return [evt for batch in self.batches for evt in batch]


def _init_with_recording(**overrides) -> RecordingTransport:
    """Bypass tracelens.init()'s transport factory so we can inject a fake
    transport directly, while still exercising the real Client/singleton
    plumbing that init() installs.

    `record_triggers=()` by default: this file's tests exercise workflow/step
    event-sequence shape, not S1.3 part c's retroactive-record buffering
    (`test_sdk_retro.py` covers that explicitly with its own `_init_with_recording`
    that leaves the default `record_triggers=("failure",)` in place). Without
    this override, every `mode="observe"` workflow here (the Config default)
    would buffer all non-workflow-start/end events and only flush them on
    failure, hiding step events from tests that don't care about retro at all.
    """
    overrides.setdefault("record_triggers", ())
    cfg = Config(project="checkout-agent", transport="none", flush_interval_s=0.02, **overrides)
    transport = RecordingTransport()
    client = Client(cfg, transport=transport)
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()
    return transport


def teardown_function() -> None:
    tracelens.shutdown()


def _body_case(evt: tlp_pb2.Event) -> str:
    return evt.WhichOneof("body")


def test_full_workflow_round_trip_event_sequence():
    transport = _init_with_recording()

    with tracelens.workflow("support-triage", input={"msg": "hi"}, tags=["v2"]) as wf:
        with tracelens.step("rerank", input={"docs": [1, 2]}) as s:
            s.set_output({"reranked": True})
            s.metric(saved_ms=120)
        with tracelens.step("second") as s2:
            s2.set_output("ok")
        wf.set_output({"final": True})

    assert tracelens.flush(timeout_s=2.0) is True
    events = transport.events()
    cases = [_body_case(e) for e in events]

    # Exact sequence includes first-seen RegisterBoundary declarations for
    # SDK-owned boundaries.
    assert cases == [
        "checkpoint",
        "register_boundary",
        "workflow_start",
        "register_boundary",
        "step_start",
        "step_end",
        "register_boundary",
        "step_start",
        "step_end",
        "workflow_end",
    ]

    (
        checkpoint_evt,
        wf_reg,
        wf_start,
        s1_reg,
        s1_start,
        s1_end,
        s2_reg,
        s2_start,
        s2_end,
        wf_end,
    ) = events

    # -- checkpoint --
    assert checkpoint_evt.checkpoint.kind == tlp_pb2.Checkpoint.WORKFLOW_START
    assert checkpoint_evt.checkpoint.checkpoint_id

    # -- register_boundary --
    assert wf_reg.register_boundary.boundary_id == "workflow:support-triage"
    assert wf_reg.register_boundary.determinism == tlp_pb2.NONDETERMINISTIC
    assert wf_reg.register_boundary.effect == tlp_pb2.EXTERNAL
    assert s1_reg.register_boundary.boundary_id == "step:rerank"
    assert s2_reg.register_boundary.boundary_id == "step:second"

    # -- workflow_start --
    assert wf_start.phase == tlp_pb2.START
    assert wf_start.determinism == tlp_pb2.NONDETERMINISTIC
    assert wf_start.effect == tlp_pb2.EXTERNAL
    assert wf_start.workflow_start.call.boundary_id == "workflow:support-triage"
    assert wf_start.workflow_start.call.invocation_index == 0
    assert wf_start.workflow_start.workflow_name == "support-triage"
    assert list(wf_start.workflow_start.tags) == ["v2"]
    assert wf_start.workflow_start.start_checkpoint_id == checkpoint_evt.checkpoint.checkpoint_id
    input_payload = MessageToDict(wf_start.workflow_start.call.input)
    assert input_payload["mediaType"] == "application/json"

    # -- nested steps share the workflow's trace_id, correct invocation_index --
    assert s1_start.trace_id == wf_start.trace_id == s2_start.trace_id
    assert s1_start.step_start.call.boundary_id == "step:rerank"
    assert s1_start.step_start.call.invocation_index == 0
    assert s2_start.step_start.call.boundary_id == "step:second"
    assert s2_start.step_start.call.invocation_index == 0  # different boundary_id, own counter

    # step parent_span_id is the workflow's span
    assert s1_start.parent_span_id == wf_start.span_id
    assert s1_start.span_id == s1_end.span_id  # START/END share span_id
    assert s2_start.span_id == s2_end.span_id
    assert s1_start.span_id != s2_start.span_id

    # step_end status/metrics
    assert s1_end.step_end.result.status == tlp_pb2.SUCCESS
    assert s1_end.attributes["saved_ms"].n == 120.0
    assert s1_end.step_end.result.metrics.duration_ms >= 0.0

    # -- workflow_end --
    assert wf_end.phase == tlp_pb2.END
    assert wf_end.determinism == tlp_pb2.NONDETERMINISTIC
    assert wf_end.effect == tlp_pb2.EXTERNAL
    assert wf_end.span_id == wf_start.span_id
    assert wf_end.workflow_end.result.status == tlp_pb2.SUCCESS
    assert wf_end.workflow_end.result.HasField("output")


def test_non_json_input_degrades_without_crashing():
    class NotJson:
        def __repr__(self) -> str:
            return "NotJson(secret-ish)"

    transport = _init_with_recording()
    with tracelens.workflow("wf", input=NotJson()) as wf:
        wf.set_output({"ok": True})

    assert tracelens.flush(timeout_s=2.0) is True
    wf_start = next(e for e in transport.events() if e.WhichOneof("body") == "workflow_start")
    value = wf_start.workflow_start.call.input
    assert value.capture_incomplete is True
    assert value.WhichOneof("repr") == "inline"
    assert b"NotJson" in value.inline


def test_step_invalid_boundary_class_degrades_without_crashing():
    transport = _init_with_recording()

    with tracelens.workflow("wf"):
        with tracelens.step("bad-class", determinism="bogus", effect="sideways"):
            pass

    assert tracelens.flush(timeout_s=2.0) is True
    events = transport.events()
    step_reg = next(
        e
        for e in events
        if e.WhichOneof("body") == "register_boundary"
        and e.register_boundary.boundary_id == "step:bad-class"
    )
    step_start = next(
        e
        for e in events
        if e.WhichOneof("body") == "step_start"
        and e.step_start.call.boundary_id == "step:bad-class"
    )

    assert step_reg.register_boundary.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
    assert step_reg.register_boundary.effect == tlp_pb2.EFFECT_UNSPECIFIED
    assert step_start.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
    assert step_start.effect == tlp_pb2.EFFECT_UNSPECIFIED


def test_register_boundary_cache_clears_when_workflow_finishes():
    _init_with_recording()

    with tracelens.workflow("wf"):
        with tracelens.step("s"):
            pass

    assert tracelens._registered_boundaries_by_trace == set()


def test_workflow_end_status_failure_path_and_exception_reraised():
    _init_with_recording()

    class BoomError(RuntimeError):
        pass

    with pytest.raises(BoomError):
        with tracelens.workflow("will-fail") as wf:
            wf.set_output("partial")
            raise BoomError("kaboom")

    assert tracelens.flush(timeout_s=2.0) is True


def test_workflow_end_failure_status_recorded_field_by_field():
    transport = _init_with_recording()

    class BoomError(RuntimeError):
        pass

    with pytest.raises(BoomError):
        with tracelens.workflow("will-fail"):
            raise BoomError("kaboom")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    wf_end = next(e for e in events if _body_case(e) == "workflow_end")
    assert wf_end.workflow_end.result.status == tlp_pb2.ERROR
    assert wf_end.workflow_end.result.error.type == "BoomError"
    assert wf_end.workflow_end.result.error.message == "kaboom"
    assert wf_end.workflow_end.result.error.stacktrace  # non-empty


def test_workflow_handle_fail_marks_failure_without_raising():
    transport = _init_with_recording()

    with tracelens.workflow("handled-failure") as wf:
        try:
            raise ValueError("caught internally")
        except ValueError as exc:
            wf.fail(exc)
        wf.set_output("recovered")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    wf_end = next(e for e in events if _body_case(e) == "workflow_end")
    assert wf_end.workflow_end.result.status == tlp_pb2.ERROR
    assert wf_end.workflow_end.result.error.type == "ValueError"


def test_step_exception_reraised_and_status_error():
    transport = _init_with_recording()

    class StepBoom(RuntimeError):
        pass

    with pytest.raises(StepBoom):
        with tracelens.workflow("wf-with-bad-step"):
            with tracelens.step("bad-step"):
                raise StepBoom("nope")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    step_end = next(e for e in events if _body_case(e) == "step_end")
    assert step_end.step_end.result.status == tlp_pb2.ERROR
    assert step_end.step_end.result.error.type == "StepBoom"


def test_workflow_fn_decorator_form():
    transport = _init_with_recording()

    @tracelens.workflow_fn("decorated-workflow")
    def handle(msg: str) -> str:
        return f"handled:{msg}"

    result = handle("hi")
    assert result == "handled:hi"

    tracelens.flush(timeout_s=2.0)
    cases = [_body_case(e) for e in transport.events()]
    assert "workflow_start" in cases
    assert "workflow_end" in cases
    wf_start = next(e for e in transport.events() if _body_case(e) == "workflow_start")
    assert wf_start.workflow_start.workflow_name == "decorated-workflow"


def test_step_fn_decorator_form():
    transport = _init_with_recording()

    @tracelens.step_fn("decorated-step")
    def rerank(docs: list) -> dict:
        return {"n": len(docs)}

    with tracelens.workflow("wf"):
        out = rerank([1, 2, 3])
    assert out == {"n": 3}

    tracelens.flush(timeout_s=2.0)
    cases = [_body_case(e) for e in transport.events()]
    assert cases.count("step_start") == 1
    assert cases.count("step_end") == 1


def test_step_default_determinism_and_effect_are_nondet_external():
    transport = _init_with_recording()
    with tracelens.workflow("wf"):
        with tracelens.step("undeclared"):
            pass
    tracelens.flush(timeout_s=2.0)
    step_start = next(e for e in transport.events() if _body_case(e) == "step_start")
    assert step_start.determinism == tlp_pb2.NONDETERMINISTIC
    assert step_start.effect == tlp_pb2.EXTERNAL


def test_step_explicit_determinism_and_effect_are_honored():
    transport = _init_with_recording()
    with tracelens.workflow("wf"):
        with tracelens.step("pure-step", determinism="deterministic", effect="pure"):
            pass
    tracelens.flush(timeout_s=2.0)
    step_start = next(e for e in transport.events() if _body_case(e) == "step_start")
    assert step_start.determinism == tlp_pb2.DETERMINISTIC
    assert step_start.effect == tlp_pb2.PURE


def test_workflow_name_must_be_nonempty_str_raises_eagerly():
    _init_with_recording()
    with pytest.raises(ValueError):
        with tracelens.workflow(""):
            pass
    with pytest.raises(ValueError):
        with tracelens.step(""):
            pass


async def test_workflow_and_step_captured_with_real_content_inside_running_event_loop():
    """Regression test for the rule-12 defect: `_build_value_sync` used to call
    `asyncio.run(...)`, which raises RuntimeError whenever the calling thread
    already has a running event loop (i.e. any async host app calling the sync
    SDK API from inside a coroutine). That took the warn-once degradation path
    silently and captured nothing. `tracelens.workflow`/`tracelens.step` are
    plain sync APIs, but this test drives them from `async def` (so there IS a
    running loop on this thread, via pytest-asyncio) to prove content is
    actually captured rather than dropped."""
    # Sanity: this test body genuinely runs inside a running event loop.
    asyncio.get_running_loop()

    transport = _init_with_recording()

    with tracelens.workflow("async-host-workflow", input={"msg": "hi"}) as wf:
        with tracelens.step("nested-step", input={"docs": [1, 2, 3]}) as s:
            s.set_output({"reranked": True})
        wf.set_output({"final": True})

    assert tracelens.flush(timeout_s=2.0) is True
    events = transport.events()
    cases = [_body_case(e) for e in events]

    # No warn-once degradation: the full real sequence was captured, not skipped.
    assert "workflow_start" in cases
    assert "step_start" in cases
    assert "step_end" in cases
    assert "workflow_end" in cases

    wf_start = next(e for e in events if _body_case(e) == "workflow_start")
    step_start = next(e for e in events if _body_case(e) == "step_start")
    step_end = next(e for e in events if _body_case(e) == "step_end")
    wf_end = next(e for e in events if _body_case(e) == "workflow_end")

    # Real content was captured (not a fallback / empty / degraded Value).
    wf_input = wf_start.workflow_start.call.input
    assert wf_input.WhichOneof("repr") == "inline"
    assert MessageToDict(wf_input)["mediaType"] == "application/json"
    expected_wf_input_bytes = b'{"msg":"hi"}'
    assert wf_input.inline == expected_wf_input_bytes

    step_input = step_start.step_start.call.input
    assert step_input.WhichOneof("repr") == "inline"
    assert step_input.inline == b'{"docs":[1,2,3]}'

    step_output = step_end.step_end.result.output
    assert step_output.WhichOneof("repr") == "inline"
    assert step_output.inline == b'{"reranked":true}'

    wf_output = wf_end.workflow_end.result.output
    assert wf_output.WhichOneof("repr") == "inline"
    assert wf_output.inline == b'{"final":true}'

    # And the nesting/status shape is intact, same as the non-async round trip.
    assert wf_end.workflow_end.result.status == tlp_pb2.SUCCESS
    assert step_end.step_end.result.status == tlp_pb2.SUCCESS
    assert step_start.parent_span_id == wf_start.span_id
