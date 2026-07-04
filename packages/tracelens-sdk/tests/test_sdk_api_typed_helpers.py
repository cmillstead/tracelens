"""Typed helpers (SPEC_3 §9.1): field-by-field body assertions against SPEC_2
§7.2's boundary table, including default determinism/effect per row.
"""

from __future__ import annotations

import threading

import tracelens
from tracelens.client import Client
from tracelens.config import Config
from tracelens_core import canonical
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


def _one_event(transport: RecordingTransport) -> tlp_pb2.Event:
    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    body_events = [e for e in events if e.WhichOneof("body") != "register_boundary"]
    assert len(body_events) == 1
    return body_events[0]


def test_router_decision_rule_strategy_is_deterministic_pure():
    transport = _init_with_recording()
    tracelens.router_decision(
        router_name="intent-router",
        input={"q": "hi"},
        chosen="faq",
        alternatives=[{"option": "faq", "score": 0.9}, {"option": "escalate", "score": 0.1}],
        chosen_score=0.9,
        threshold=0.5,
        strategy="rule",
        reason="keyword match",
    )
    evt = _one_event(transport)
    assert evt.WhichOneof("body") == "router"
    assert evt.determinism == tlp_pb2.DETERMINISTIC
    assert evt.effect == tlp_pb2.PURE
    body = evt.router
    assert body.call.boundary_id == "router:intent-router"
    assert body.router_name == "intent-router"
    assert body.strategy == "rule"
    assert body.chosen == "faq"
    assert body.chosen_score == 0.9
    assert body.threshold == 0.5
    assert body.reason == "keyword match"
    assert [a.option for a in body.alternatives] == ["faq", "escalate"]
    assert [round(a.score, 2) for a in body.alternatives] == [0.9, 0.1]


def test_router_decision_llm_strategy_is_unspecified():
    transport = _init_with_recording()
    tracelens.router_decision(router_name="r", chosen="a", strategy="llm")
    evt = _one_event(transport)
    assert evt.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
    assert evt.effect == tlp_pb2.EFFECT_UNSPECIFIED


def test_validation_default_deterministic_pure():
    transport = _init_with_recording()
    tracelens.validation(
        validator="json-schema.order-v2",
        passed=False,
        failures=[{"path": "$.items[2].price", "rule": "type", "message": "expected number"}],
        target="span-abc",
        action_taken="retry",
        attempt=2,
    )
    evt = _one_event(transport)
    assert evt.determinism == tlp_pb2.DETERMINISTIC
    assert evt.effect == tlp_pb2.PURE
    body = evt.validation
    assert body.call.boundary_id == "validation:json-schema.order-v2"
    assert body.validator == "json-schema.order-v2"
    assert body.passed is False
    assert body.target_span_id == "span-abc"
    assert body.attempt == 2
    assert body.action_taken == "retry"
    assert len(body.failures) == 1
    assert body.failures[0].path == "$.items[2].price"
    assert body.failures[0].rule == "type"


def test_memory_read_default_read_effect():
    transport = _init_with_recording()
    tracelens.memory_read("redis.user-prefs", "user:42", {"theme": "dark"}, hit=True)
    evt = _one_event(transport)
    assert evt.effect == tlp_pb2.READ
    assert evt.determinism == tlp_pb2.NONDETERMINISTIC
    body = evt.memory_op
    assert body.call.boundary_id == "memory:redis.user-prefs"
    assert body.op == tlp_pb2.MemoryOp.READ
    assert list(body.keys) == ["user:42"]
    assert body.hit is True


def test_memory_write_default_write_effect():
    transport = _init_with_recording()
    tracelens.memory_write("redis.user-prefs", "user:42", {"theme": "light"})
    evt = _one_event(transport)
    assert evt.effect == tlp_pb2.WRITE
    assert evt.memory_op.op == tlp_pb2.MemoryOp.WRITE
    assert evt.memory_op.hit is True


def test_cache_hit_default_deterministic_read():
    transport = _init_with_recording()
    tracelens.cache_hit("llm-response", "key123", saved_cost_usd=0.02, saved_ms=800.0)
    evt = _one_event(transport)
    assert evt.determinism == tlp_pb2.DETERMINISTIC
    assert evt.effect == tlp_pb2.READ
    body = evt.cache_op
    assert body.call.boundary_id == "cache:llm-response"
    assert body.hit is True
    assert body.namespace == "llm-response"
    assert body.saved_cost_usd == 0.02
    assert body.saved_ms == 800.0


def test_cache_miss():
    transport = _init_with_recording()
    tracelens.cache_miss("llm-response", "key123")
    evt = _one_event(transport)
    assert evt.cache_op.hit is False
    assert evt.cache_op.saved_cost_usd == 0.0


def test_state_changed_default_deterministic_write():
    transport = _init_with_recording()
    tracelens.state_changed("langgraph.checkpointer", "$.counter", 1, 2)
    evt = _one_event(transport)
    assert evt.determinism == tlp_pb2.DETERMINISTIC
    assert evt.effect == tlp_pb2.WRITE
    body = evt.state_change
    assert body.call.boundary_id == "state:langgraph.checkpointer"
    assert body.scope == "langgraph.checkpointer"
    assert body.path == "$.counter"


def test_external_input_default_nondeterministic_external():
    transport = _init_with_recording()
    tracelens.external_input(
        kind="webhook.stripe",
        payload={"event": "charge.succeeded"},
        source="stripe",
        comment="retry webhook",
    )
    evt = _one_event(transport)
    assert evt.determinism == tlp_pb2.NONDETERMINISTIC
    assert evt.effect == tlp_pb2.EXTERNAL
    body = evt.input
    assert body.call.boundary_id == "input:webhook.stripe"
    assert body.source == "stripe"
    assert body.comment == "retry webhook"


def test_log_point_event_unspecified_determinism_effect():
    transport = _init_with_recording()
    tracelens.log("warn", "fallback engaged", data={"reason": "timeout"})
    evt = _one_event(transport)
    assert evt.phase == tlp_pb2.POINT
    assert evt.determinism == tlp_pb2.DETERMINISM_UNSPECIFIED
    assert evt.effect == tlp_pb2.EFFECT_UNSPECIFIED
    assert evt.log.level == "warn"
    assert evt.log.message == "fallback engaged"


def test_raw_emit_escape_hatch_honors_explicit_determinism_and_effect():
    transport = _init_with_recording()
    tracelens.emit(
        body=("log", tlp_pb2.Log(level="error", message="raw")),
        determinism="seeded",
        effect="pure",
    )
    evt = _one_event(transport)
    assert evt.determinism == tlp_pb2.SEEDED
    assert evt.effect == tlp_pb2.PURE


def test_invocation_index_increments_per_boundary_id():
    transport = _init_with_recording()
    tracelens.cache_hit("ns", "k1")
    tracelens.cache_hit("ns", "k2")
    tracelens.cache_miss("other-ns", "k3")
    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    ns_events = [e for e in events if e.cache_op.namespace == "ns"]
    other_events = [e for e in events if e.cache_op.namespace == "other-ns"]
    assert [e.cache_op.call.invocation_index for e in ns_events] == [0, 1]
    assert [e.cache_op.call.invocation_index for e in other_events] == [0]


def test_capture_content_false_yields_digest_only_value():
    transport = _init_with_recording(capture_content=False)
    tracelens.cache_hit("ns", "secret-key-value")
    evt = _one_event(transport)
    value = evt.cache_op.call.input
    assert value.digest  # sha256 always present
    assert value.size_bytes > 0
    assert value.WhichOneof("repr") is None  # neither inline nor blob content attached
    assert len(value.redactions) == 1
    assert value.redactions[0].detector == "capture_content=false"


def test_capture_content_true_yields_inline_content_for_small_values():
    transport = _init_with_recording(capture_content=True)
    tracelens.cache_hit("ns", "small-key")
    evt = _one_event(transport)
    value = evt.cache_op.call.input
    assert value.WhichOneof("repr") == "inline"
    assert value.inline  # non-empty canonical JSON bytes


def test_standard_redaction_records_metadata_and_hashes_pre_redaction_content():
    transport = _init_with_recording(redact="standard")
    payload = {"email": "contact jane.doe@example.com"}
    tracelens.cache_hit("ns", payload)
    evt = _one_event(transport)
    value = evt.cache_op.call.input
    assert value.digest == canonical.digest_json(payload)
    assert b"jane.doe@example.com" not in value.inline
    assert b"<redacted:email>" in value.inline
    assert [(r.json_path, r.detector) for r in value.redactions] == [("$.email", "email")]


def test_strict_redaction_strips_string_content():
    transport = _init_with_recording(redact="strict")
    tracelens.cache_hit("ns", {"secret": "hide-me"})
    evt = _one_event(transport)
    value = evt.cache_op.call.input
    assert b"hide-me" not in value.inline
    assert b"__digest__" in value.inline
    assert value.redactions[0].detector == "strict"


def test_invalid_redaction_profile_fails_closed_to_digest_only():
    transport = _init_with_recording(redact="mystery")
    tracelens.cache_hit("ns", {"secret": "hide-me"})
    evt = _one_event(transport)
    value = evt.cache_op.call.input
    assert value.digest
    assert value.WhichOneof("repr") is None
    assert value.redactions[0].detector == "invalid-redaction-profile"
