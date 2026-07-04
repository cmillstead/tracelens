"""tracelens/__init__.py: init/shutdown/flush lifecycle + uninitialized safety.
Spec: SPEC_3 §9.1 (init signature), §9.5 (config resolution).
"""

from __future__ import annotations

import logging
import random
import threading
import time
import uuid

import tracelens
from tracelens_core.generated.tlp.v2 import tlp_pb2


class RecordingTransport:
    """Fake transport: records every batch handed to it by the flusher thread,
    thread-safely (the flusher runs on its own daemon thread)."""

    def __init__(self) -> None:
        self.batches: list[list[tlp_pb2.Event]] = []
        self._lock = threading.Lock()

    def send(self, batch: list[tlp_pb2.Event]) -> None:
        with self._lock:
            self.batches.append(list(batch))

    def events(self) -> list[tlp_pb2.Event]:
        with self._lock:
            return [evt for batch in self.batches for evt in batch]


def teardown_function() -> None:
    # Every test in this module calls tracelens.init(); always leave the
    # module-level singleton clean for the next test file.
    tracelens.shutdown()


def test_init_is_idempotent_and_shuts_down_old_client():
    tracelens.init(project="p1", transport="none", flush_interval_s=100.0)
    first_client = tracelens._client
    tracelens.init(project="p2", transport="none", flush_interval_s=100.0)
    second_client = tracelens._client
    assert first_client is not second_client
    assert not first_client._thread.is_alive()  # old client was shut down
    assert tracelens._config.project == "p2"


def test_init_reconfigures_context_patches_exactly():
    original_time = time.time
    original_random = random.random
    original_uuid4 = uuid.uuid4

    tracelens.init(
        project="p1",
        transport="none",
        patch_time=False,
        patch_random=False,
        patch_uuid=False,
    )
    assert time.time is original_time
    assert random.random is original_random
    assert uuid.uuid4 is original_uuid4

    tracelens.init(
        project="p1",
        transport="none",
        patch_time=True,
        patch_random=True,
        patch_uuid=True,
    )
    assert time.time is not original_time
    assert random.random is not original_random
    assert uuid.uuid4 is not original_uuid4

    tracelens.init(
        project="p1",
        transport="none",
        patch_time=False,
        patch_random=False,
        patch_uuid=False,
    )
    assert time.time is original_time
    assert random.random is original_random
    assert uuid.uuid4 is original_uuid4


def test_disabled_env_var_installs_noop_client(monkeypatch):
    monkeypatch.setenv("TRACELENS_DISABLED", "1")
    tracelens.init(project="p1")
    assert tracelens._config.disabled is True
    # A real (no-op) client is installed -- calls are safe, nothing crashes.
    with tracelens.workflow("wf") as wf:
        wf.set_output({"ok": True})
    monkeypatch.delenv("TRACELENS_DISABLED", raising=False)


def test_transport_none_is_a_safe_sink():
    tracelens.init(project="p1", transport="none", flush_interval_s=0.05)
    with tracelens.workflow("wf"):
        pass
    assert tracelens.flush(timeout_s=2.0) is True


def test_uninitialized_public_functions_are_safe_noops(caplog):
    # No tracelens.init() call in this test at all.
    caplog.set_level(logging.WARNING, logger="tracelens")

    # None of these may raise.
    tracelens.emit(body=("log", tlp_pb2.Log(level="info", message="x")))
    tracelens.log("info", "hello")
    tracelens.router_decision(router_name="r", chosen="a")
    tracelens.memory_read("store", "key")
    tracelens.cache_hit("c", "k")
    tracelens.state_changed("scope", "$.x", 1, 2)
    tracelens.external_input(kind="webhook.stripe")
    tracelens.validation(validator="v", passed=True)

    with tracelens.workflow("wf") as wf:
        wf.set_output(1)
        with tracelens.step("s") as s:
            s.set_output(2)

    assert tracelens.flush() is False
    assert tracelens.trace_url() is None
    assert any("tracelens" in r.message or "called before" in r.message for r in caplog.records)


def test_flush_and_shutdown_are_noop_safe_when_uninitialized():
    # Calling shutdown() with no prior init() must not raise.
    tracelens.shutdown()
    assert tracelens.flush(timeout_s=0.1) is False
