"""Fact-extraction unit tests. Spec: SPEC_2 §7.7 (score table) + R1 amendments.
Each test isolates ONE deduction-triggering fact via a tiny synthetic event set.
"""

from __future__ import annotations

from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.finalize import extract_facts

from .helpers import make_event


def test_any_observe_mode_true_when_any_event_is_observe():
    events = [
        make_event(capture_mode=tlp_pb2.RECORD, lamport=1),
        make_event(capture_mode=tlp_pb2.OBSERVE, lamport=2),
    ]
    facts = extract_facts(events)
    assert facts.any_observe_mode is True


def test_any_observe_mode_false_when_all_record():
    events = [make_event(capture_mode=tlp_pb2.RECORD, lamport=1)]
    assert extract_facts(events).any_observe_mode is False


def test_has_start_checkpoint_true_when_checkpoint_id_matches():
    trace_id = "trc-1"
    events = [
        make_event(
            trace_id=trace_id,
            lamport=1,
            body_type="workflow_start",
        ),
    ]
    # workflow_start needs a start_checkpoint_id + matching checkpoint event.
    events[0].workflow_start.start_checkpoint_id = "ckpt-a"
    events.append(
        make_event(trace_id=trace_id, lamport=2, body_type="checkpoint", checkpoint_id="ckpt-a")
    )
    facts = extract_facts(events)
    assert facts.has_start_checkpoint is True


def test_has_start_checkpoint_false_when_id_empty():
    events = [make_event(lamport=1, body_type="workflow_start")]
    assert extract_facts(events).has_start_checkpoint is False


def test_has_start_checkpoint_false_when_no_matching_checkpoint_event():
    events = [make_event(lamport=1, body_type="workflow_start")]
    events[0].workflow_start.start_checkpoint_id = "ckpt-missing"
    facts = extract_facts(events)
    assert facts.has_start_checkpoint is False


def test_memory_ops_without_snapshot_true_when_no_checkpoint_memory():
    events = [make_event(lamport=1, body_type="memory_op")]
    facts = extract_facts(events)
    assert facts.memory_ops_without_snapshot is True


def test_memory_ops_without_snapshot_false_when_checkpoint_carries_memory():
    events = [
        make_event(lamport=1, body_type="memory_op"),
        make_event(
            lamport=2,
            body_type="checkpoint",
            checkpoint_id="ckpt-a",
            checkpoint_json='{"memory": {"store": {"cofr": {"entries": {"k": {}}}}}}',
        ),
    ]
    facts = extract_facts(events)
    assert facts.memory_ops_without_snapshot is False


def test_capture_incomplete_values_counts_across_call_and_result():
    call_event = make_event(lamport=1, body_type="model_request")
    call_event.model_request.call.input.capture_incomplete = True
    result_event = make_event(lamport=2, body_type="model_response")
    result_event.model_response.result.output.capture_incomplete = True
    facts = extract_facts([call_event, result_event])
    assert facts.capture_incomplete_values == 2


def test_unspecified_boundaries_counts_distinct_boundary_ids():
    e1 = make_event(
        lamport=1,
        body_type="memory_op",
        determinism=tlp_pb2.DETERMINISM_UNSPECIFIED,
        effect=tlp_pb2.READ,
    )
    e2 = make_event(
        lamport=2,
        body_type="memory_op",
        determinism=tlp_pb2.DETERMINISM_UNSPECIFIED,
        effect=tlp_pb2.READ,
    )  # same boundary_id "memory:default" -- should count once, not twice
    e3 = make_event(
        lamport=3,
        body_type="step_start",
        boundary_id="step:other",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.EFFECT_UNSPECIFIED,
    )
    facts = extract_facts([e1, e2, e3])
    assert facts.unspecified_boundaries == 2  # memory:default (once) + step:other


def test_unspecified_boundaries_zero_when_fully_specified():
    e1 = make_event(
        lamport=1,
        body_type="memory_op",
        determinism=tlp_pb2.DETERMINISTIC,
        effect=tlp_pb2.READ,
    )
    facts = extract_facts([e1])
    assert facts.unspecified_boundaries == 0


def test_uninstrumented_network_detected():
    events = [make_event(lamport=1, body_type="uninstrumented_io")]
    assert extract_facts(events).uninstrumented_network_detected is True


def test_uninstrumented_network_not_detected_when_absent():
    events = [make_event(lamport=1, body_type="log")]
    assert extract_facts(events).uninstrumented_network_detected is False


def test_provenance_unknown_only_true():
    event = make_event(lamport=1, body_type="model_request")
    event.model_request.call.input.derived_from.add(
        event_id="e1", field_path="$.x", transform="unknown"
    )
    facts = extract_facts([event])
    assert facts.provenance_unknown_only is True


def test_provenance_unknown_only_false_when_a_known_transform_present():
    event = make_event(lamport=1, body_type="model_request")
    event.model_request.call.input.derived_from.add(
        event_id="e1", field_path="$.x", transform="template:abc"
    )
    facts = extract_facts([event])
    assert facts.provenance_unknown_only is False


def test_provenance_unknown_only_false_when_no_provenance_at_all():
    events = [make_event(lamport=1, body_type="log")]
    assert extract_facts(events).provenance_unknown_only is False


def test_missing_model_pins_true_when_snapshot_empty():
    event = make_event(lamport=1, body_type="model_response", model_snapshot="")
    facts = extract_facts([event])
    assert facts.missing_model_pins is True
    assert facts.snapshot_unavailable_reason_recorded is False


def test_missing_model_pins_softened_when_reason_recorded():
    event = make_event(
        lamport=1,
        body_type="model_response",
        model_snapshot="",
        snapshot_unavailable_reason="provider omitted snapshot id",
    )
    facts = extract_facts([event])
    assert facts.missing_model_pins is True
    assert facts.snapshot_unavailable_reason_recorded is True


def test_missing_model_pins_false_when_snapshot_present():
    event = make_event(lamport=1, body_type="model_response", model_snapshot="claude-x")
    facts = extract_facts([event])
    assert facts.missing_model_pins is False


def test_external_inputs_present():
    events = [make_event(lamport=1, body_type="input")]
    assert extract_facts(events).external_inputs_present is True


def test_streaming_uncaptured_true_when_no_chunk_event():
    span_id = "span-stream"
    event = make_event(lamport=1, span_id=span_id, body_type="model_request", stream=True)
    facts = extract_facts([event])
    assert facts.streaming_uncaptured is True


def test_streaming_uncaptured_false_when_chunk_present():
    span_id = "span-stream"
    request_event = make_event(lamport=1, span_id=span_id, body_type="model_request", stream=True)
    chunk_event = make_event(lamport=2, span_id=span_id, body_type="model_stream_chunk")
    facts = extract_facts([request_event, chunk_event])
    assert facts.streaming_uncaptured is False


def test_streaming_uncaptured_false_when_not_streaming():
    event = make_event(lamport=1, body_type="model_request", stream=False)
    facts = extract_facts([event])
    assert facts.streaming_uncaptured is False
