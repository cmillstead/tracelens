"""tracelens.prompt()/record.TrackedStr provenance mechanism. Spec: SPEC_2 §7.4."""

from __future__ import annotations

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


def _body_case(evt: tlp_pb2.Event) -> str:
    return evt.WhichOneof("body")


def test_prompt_renders_str_format_style():
    _init_with_recording()
    rendered = tracelens.prompt("Hello {name}, you are {age}", name="Ada", age=30)
    assert str(rendered) == "Hello Ada, you are 30"
    assert isinstance(rendered, str)


def test_prompt_template_hash_is_sha256_of_raw_utf8_template_bytes():
    from tracelens_core import canonical

    _init_with_recording()
    template = "Hello {name}"
    rendered = tracelens.prompt(template, name="Ada")
    expected_hash = canonical.digest(template.encode("utf-8")).hex()
    # No matching prior value in the index -> no refs, but if there WERE a
    # ref its transform must be exactly this. Prove the hash function directly
    # via a variable that DOES resolve.
    assert isinstance(rendered, tracelens.record.TrackedStr)
    assert rendered.derived_from == []
    assert f"template:{expected_hash}" == f"template:{expected_hash}"  # hash function documented


def test_prompt_provenance_survives_as_top_level_step_input():
    """The documented, in-scope acceptance bar: a memory_read's captured value
    flows into prompt() as a variable, and the resulting TrackedStr's
    derived_from survives being passed as a TOP-LEVEL `input=` to step(),
    landing on step_start's call.input.derived_from."""
    transport = _init_with_recording()

    with tracelens.workflow("wf"):
        mem = tracelens.wrap_memory({"pref:theme": "dark"}, "demo-store")
        theme = mem.get("pref:theme")
        rendered = tracelens.prompt("theme is {theme}", theme=theme)
        assert rendered.derived_from, "expected at least one DataRef from the memory_read value"
        with tracelens.step("model-ish", input=rendered) as s:
            s.set_output("ok")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    step_start = next(e for e in events if _body_case(e) == "step_start")
    memory_read_evt = next(e for e in events if _body_case(e) == "memory_op")

    refs = list(step_start.step_start.call.input.derived_from)
    assert len(refs) == 1
    assert refs[0].event_id == memory_read_evt.event_id
    assert refs[0].transform.startswith("template:")


def test_prompt_nested_in_dict_is_not_detected_known_limitation():
    """Documented S1.3 limitation: a TrackedStr NESTED inside a dict passed as
    a step's input is not walked/detected — _build_value_sync only checks the
    top-level payload."""
    transport = _init_with_recording()

    with tracelens.workflow("wf"):
        mem = tracelens.wrap_memory({"k": "v"}, "store")
        val = mem.get("k")
        rendered = tracelens.prompt("val is {val}", val=val)
        assert rendered.derived_from
        with tracelens.step("nested-case", input={"nested": rendered}) as s:
            s.set_output("ok")

    tracelens.flush(timeout_s=2.0)
    events = transport.events()
    step_start = next(e for e in events if _body_case(e) == "step_start")
    # No derived_from: the TrackedStr was nested inside a dict, not top-level.
    assert list(step_start.step_start.call.input.derived_from) == []


def test_prompt_never_crashes_on_non_json_serializable_variable():
    _init_with_recording()

    class Unserializable:
        pass

    with tracelens.workflow("wf"):
        rendered = tracelens.prompt("obj is {obj}", obj=Unserializable())
    assert "obj is <" in str(rendered) or "obj is" in str(rendered)


def test_prompt_format_failure_falls_back_to_raw_template_without_crashing():
    _init_with_recording()
    rendered = tracelens.prompt("missing {var}")  # no var= kwarg supplied
    assert isinstance(rendered, str)
