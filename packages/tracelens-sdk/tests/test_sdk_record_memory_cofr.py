"""tracelens.wrap_memory() COFR (copy-on-first-read) semantics. Spec: SPEC_2
§7.6 [DECISION] "captured at first read, before any workflow write". Tests all
three cases explicitly: read-only (captured), read-then-write (captured at
first read), write-then-read (never captured).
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


def _checkpoint_json(events: list[tlp_pb2.Event]) -> dict:
    checkpoint_evt = next(e for e in events if e.WhichOneof("body") == "checkpoint")
    return json.loads(checkpoint_evt.attributes["checkpoint_json"].s)


def test_cofr_read_only_key_is_captured():
    """WORKFLOW_START checkpoints are built synchronously at `workflow()`
    ENTRY, before the `with` block's body runs (existing part-b architecture:
    the checkpoint claims to represent state "at workflow start", genuinely
    before the body executes) — so a read that should land in THIS workflow's
    checkpoint must happen before `workflow()` is entered. `wrap_memory()`'s
    proxy and its COFR bookkeeping are process-level (not trace-scoped, a
    documented S1.3 limitation), so reading before entering the `with` block
    is the correct way to prove "read-only key is captured"."""
    transport = _init_with_recording()
    store_name = "s-readonly"
    mem = tracelens.wrap_memory({"pref:theme": "dark"}, store_name)
    mem.get("pref:theme")

    with tracelens.workflow("wf"):
        pass

    tracelens.flush(timeout_s=2.0)
    data = _checkpoint_json(transport.events())
    entries = data["memory"][store_name]["cofr"]["entries"]
    assert "pref:theme" in entries


def test_cofr_read_then_write_captures_pre_write_value():
    transport = _init_with_recording()
    store_name = "s-read-then-write"
    mem = tracelens.wrap_memory({"k": "before"}, store_name)
    mem.get("k")  # first read: captures "before"
    mem.put("k", "after")  # subsequent write must not overwrite COFR

    with tracelens.workflow("wf"):
        pass

    tracelens.flush(timeout_s=2.0)
    data = _checkpoint_json(transport.events())
    entries = data["memory"][store_name]["cofr"]["entries"]
    assert "k" in entries
    import base64

    inline = entries["k"]["inline"]
    decoded = json.loads(base64.b64decode(inline))
    assert decoded == "before"


def test_cofr_write_then_read_excludes_key_permanently():
    transport = _init_with_recording()
    store_name = "s-write-then-read"
    mem = tracelens.wrap_memory({}, store_name)
    mem.put("new_key", "v1")  # write first
    mem.get("new_key")  # read AFTER write: must NOT be captured

    with tracelens.workflow("wf"):
        pass

    tracelens.flush(timeout_s=2.0)
    data = _checkpoint_json(transport.events())
    memory_section = data.get("memory", {})
    if store_name in memory_section:
        entries = memory_section[store_name].get("cofr", {}).get("entries", {})
        assert "new_key" not in entries


def test_memory_proxy_emits_memory_read_and_write_events_via_typed_helpers():
    transport = _init_with_recording()
    mem = tracelens.wrap_memory({"a": 1}, "store-events")

    with tracelens.workflow("wf"):
        mem.get("a")
        mem.put("b", 2)

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    memory_ops = [e for e in events if e.WhichOneof("body") == "memory_op"]
    ops = [e.memory_op.op for e in memory_ops]
    assert tlp_pb2.MemoryOp.READ in ops
    assert tlp_pb2.MemoryOp.WRITE in ops


def test_plain_dict_store_supports_get_put_delete_contains():
    tracelens.shutdown()
    store = {"x": 1}
    mem = tracelens.wrap_memory(store, "plain-dict-store")
    assert mem.get("x") == 1
    assert "x" in mem
    mem.put("y", 2)
    assert store["y"] == 2
    mem.delete("x")
    assert "x" not in store
