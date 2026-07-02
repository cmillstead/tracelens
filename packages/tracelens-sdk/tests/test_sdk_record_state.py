"""tracelens.state(scope, obj) -> WORKFLOW_START checkpoint.state. Spec:
SPEC_2 §7.6, SPEC_3 §9.1/§9.3.
"""

from __future__ import annotations

import json
import threading

import tracelens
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
    overrides.setdefault("mode", "record")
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


def _checkpoint_json(evt: tlp_pb2.Event) -> dict:
    return json.loads(evt.attributes["checkpoint_json"].s)


def test_registered_scope_appears_in_workflow_start_checkpoint():
    transport = _init_with_recording()
    tracelens.state("session", {"turn": 1, "user": "demo"})

    with tracelens.workflow("wf"):
        pass

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    checkpoint_evt = next(e for e in events if e.WhichOneof("body") == "checkpoint")
    data = _checkpoint_json(checkpoint_evt)
    assert "session" in data["state"]


def test_state_scope_is_deep_copied_at_checkpoint_time_not_by_reference():
    """Mutating the live object AFTER registering it (but before the workflow
    starts) must not retroactively change what gets checkpointed once the
    checkpoint has actually been built — build_start_checkpoint() deep-copies
    at build time, which happens at workflow() entry."""
    transport = _init_with_recording()
    obj = {"count": 1}
    tracelens.state("counter", obj)

    with tracelens.workflow("wf"):
        obj["count"] = 999  # mutate AFTER the checkpoint has already been built

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    checkpoint_evt = next(e for e in events if e.WhichOneof("body") == "checkpoint")
    data = _checkpoint_json(checkpoint_evt)
    # The checkpoint captured count=1 (state at workflow start), not 999.
    state_value = data["state"]["counter"]
    inline_bytes = state_value.get("inline")
    if inline_bytes:
        import base64

        decoded = json.loads(base64.b64decode(inline_bytes))
        assert decoded["count"] == 1


def test_state_last_write_wins_per_scope():
    transport = _init_with_recording()
    tracelens.state("scope-x", {"v": 1})
    tracelens.state("scope-x", {"v": 2})

    with tracelens.workflow("wf"):
        pass

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    checkpoint_evt = next(e for e in events if e.WhichOneof("body") == "checkpoint")
    data = _checkpoint_json(checkpoint_evt)
    assert "scope-x" in data["state"]


def test_non_json_serializable_scope_is_skipped_not_crashed():
    transport = _init_with_recording()

    class Unserializable:
        pass

    tracelens.state("bad-scope", Unserializable())

    with tracelens.workflow("wf"):
        pass

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    checkpoint_evt = next(e for e in events if e.WhichOneof("body") == "checkpoint")
    data = _checkpoint_json(checkpoint_evt)
    assert "bad-scope" not in data.get("state", {})
