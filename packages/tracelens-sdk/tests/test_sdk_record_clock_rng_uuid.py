"""tracelens.now()/random()/uuid4() + context-scoped patches. Spec: SPEC_2
§7.5, SPEC_3 §9.3 ("Clock/RNG/UUID patches are context-scoped (only inside
workflow context)").
"""

from __future__ import annotations

import random as random_stdlib
import threading
import time
import uuid as uuid_stdlib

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
    tracelens.record.remove_patches()
    tracelens.shutdown()


def _body_cases(events: list[tlp_pb2.Event]) -> list[str]:
    return [e.WhichOneof("body") for e in events]


# ---------------------------------------------------------------------------
# Direct now()/random()/uuid4() calls
# ---------------------------------------------------------------------------


def test_now_observe_mode_is_passthrough_no_event():
    transport = _init_with_recording(mode="observe")
    with tracelens.workflow("wf"):
        value = tracelens.now()
    assert isinstance(value, float)
    tracelens.flush(timeout_s=2.0)
    assert "clock_read" not in _body_cases(transport.events())


def test_now_record_mode_emits_clock_read():
    transport = _init_with_recording(mode="record")
    with tracelens.workflow("wf"):
        value = tracelens.now()
    assert isinstance(value, float)
    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    clock_evts = [e for e in events if e.WhichOneof("body") == "clock_read"]
    assert len(clock_evts) == 1
    assert clock_evts[0].determinism == tlp_pb2.NONDETERMINISTIC
    assert clock_evts[0].effect == tlp_pb2.READ
    assert clock_evts[0].clock_read.call.boundary_id == "clock:system"


def test_random_record_mode_emits_random_draw_seeded_pure():
    transport = _init_with_recording(mode="record")
    with tracelens.workflow("wf"):
        value = tracelens.random(low=0.0, high=1.0)
    assert 0.0 <= value < 1.0
    tracelens.flush(timeout_s=2.0)
    evt = next(e for e in transport.events() if e.WhichOneof("body") == "random_draw")
    assert evt.determinism == tlp_pb2.SEEDED
    assert evt.effect == tlp_pb2.PURE
    assert evt.random_draw.call.boundary_id == "rng:default"
    assert evt.random_draw.distribution == "uniform"


def test_random_gauss_distribution():
    _init_with_recording(mode="record")
    with tracelens.workflow("wf"):
        value = tracelens.random(distribution="gauss", mu=0.0, sigma=1.0)
    assert isinstance(value, float)


def test_random_unsupported_distribution_falls_back_to_uniform():
    _init_with_recording(mode="record")
    with tracelens.workflow("wf"):
        value = tracelens.random(distribution="not-a-real-dist")
    assert 0.0 <= value < 1.0


def test_uuid4_record_mode_emits_uuid_gen():
    transport = _init_with_recording(mode="record")
    with tracelens.workflow("wf"):
        value = tracelens.uuid4()
    tracelens.flush(timeout_s=2.0)
    evt = next(e for e in transport.events() if e.WhichOneof("body") == "uuid_gen")
    assert evt.determinism == tlp_pb2.NONDETERMINISTIC
    assert evt.effect == tlp_pb2.PURE
    assert evt.uuid_gen.call.boundary_id == "uuid:default"
    assert evt.uuid_gen.value == str(value)


def test_uuid4_observe_mode_no_event():
    transport = _init_with_recording(mode="observe")
    with tracelens.workflow("wf"):
        tracelens.uuid4()
    tracelens.flush(timeout_s=2.0)
    assert "uuid_gen" not in _body_cases(transport.events())


# ---------------------------------------------------------------------------
# Context-scoped monkeypatches
# ---------------------------------------------------------------------------


def test_patched_time_outside_workflow_is_real_value_no_event():
    transport = _init_with_recording(
        mode="record", patch_time=True, patch_random=True, patch_uuid=True
    )
    tracelens.record.install_patches(tracelens._config)
    try:
        before = time.time()
        value = time.time()
        after = time.time()
        assert before <= value <= after + 1.0
        tracelens.flush(timeout_s=2.0)
        assert "clock_read" not in _body_cases(transport.events())
    finally:
        tracelens.record.remove_patches()


def test_patched_time_inside_record_workflow_emits_event():
    transport = _init_with_recording(
        mode="record", patch_time=True, patch_random=False, patch_uuid=False
    )
    tracelens.record.install_patches(tracelens._config)
    try:
        with tracelens.workflow("wf"):
            value = time.time()
        assert isinstance(value, float)
        tracelens.flush(timeout_s=2.0)
        assert "clock_read" in _body_cases(transport.events())
    finally:
        tracelens.record.remove_patches()


def test_patched_time_inside_observe_workflow_no_event_even_though_patched():
    transport = _init_with_recording(mode="observe", patch_time=True, record_triggers=())
    tracelens.record.install_patches(tracelens._config)
    try:
        with tracelens.workflow("wf"):
            time.time()
        tracelens.flush(timeout_s=2.0)
        assert "clock_read" not in _body_cases(transport.events())
    finally:
        tracelens.record.remove_patches()


def test_patched_random_and_uuid_behave_like_stdlib_contract():
    _init_with_recording(mode="record", patch_random=True, patch_uuid=True)
    tracelens.record.install_patches(tracelens._config)
    try:
        with tracelens.workflow("wf"):
            r = random_stdlib.random()
            u = uuid_stdlib.uuid4()
        assert 0.0 <= r < 1.0
        assert isinstance(u, uuid_stdlib.UUID)
    finally:
        tracelens.record.remove_patches()


def test_install_patches_is_idempotent():
    _init_with_recording(mode="record", patch_time=True)
    tracelens.record.install_patches(tracelens._config)
    first = time.time
    tracelens.record.install_patches(tracelens._config)  # second call: no-op
    assert time.time is first
    tracelens.record.remove_patches()


def test_remove_patches_restores_originals_exactly():
    _init_with_recording(mode="record", patch_time=True, patch_random=True, patch_uuid=True)
    original_time = time.time
    original_random = random_stdlib.random
    original_uuid4 = uuid_stdlib.uuid4
    tracelens.record.install_patches(tracelens._config)
    assert time.time is not original_time
    tracelens.record.remove_patches()
    assert time.time is original_time
    assert random_stdlib.random is original_random
    assert uuid_stdlib.uuid4 is original_uuid4
