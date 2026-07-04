"""Fact-extraction unit tests. Spec: SPEC_2 §7.7 (score table) + R1 amendments.
Each test isolates ONE deduction-triggering fact via a tiny synthetic event set.
"""

from __future__ import annotations

from tracelens_core.generated.tlp.v2 import tlp_pb2
from tracelens_server.finalize import extract_facts, summary_to_public_dict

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


def test_capture_incomplete_values_counts_all_nested_value_fields():
    events = []

    state_event = make_event(lamport=1, body_type="log")
    state_event.ClearField("log")
    state_event.state_change.CopyFrom(
        tlp_pb2.StateChange(
            call=tlp_pb2.BoundaryCall(boundary_id="state:graph"),
            old=tlp_pb2.Value(capture_incomplete=True),
            new=tlp_pb2.Value(capture_incomplete=True),
        )
    )
    events.append(state_event)

    external_input = make_event(lamport=2, body_type="input")
    external_input.input.payload.capture_incomplete = True
    events.append(external_input)

    log_event = make_event(lamport=3, body_type="log")
    log_event.log.data.capture_incomplete = True
    events.append(log_event)

    chunk_event = make_event(lamport=4, body_type="model_stream_chunk")
    chunk_event.model_stream_chunk.delta.capture_incomplete = True
    events.append(chunk_event)

    model_request = make_event(lamport=5, body_type="model_request")
    model_request.model_request.response_format.capture_incomplete = True
    model_request.model_request.tools_offered.add(
        name="search", schema=tlp_pb2.Value(capture_incomplete=True)
    )
    events.append(model_request)

    model_response = make_event(lamport=6, body_type="model_response")
    model_response.model_response.tool_calls.add(
        tool_call_id="tc-1",
        name="search",
        arguments=tlp_pb2.Value(capture_incomplete=True),
    )
    events.append(model_response)

    retrieval = make_event(lamport=7, body_type="log")
    retrieval.ClearField("log")
    retrieval.retrieval_end.CopyFrom(
        tlp_pb2.RetrievalEnd(
            result=tlp_pb2.BoundaryResult(status=tlp_pb2.SUCCESS),
            candidates=[
                tlp_pb2.Candidate(
                    doc_id="doc-1",
                    content=tlp_pb2.Value(capture_incomplete=True),
                    metadata=tlp_pb2.Value(capture_incomplete=True),
                )
            ],
        )
    )
    events.append(retrieval)

    facts = extract_facts(events)
    assert facts.capture_incomplete_values == 10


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


def test_register_boundary_declaration_satisfies_unspecified_envelope():
    register = make_event(lamport=1, body_type="log")
    register.ClearField("log")
    register.register_boundary.CopyFrom(
        tlp_pb2.RegisterBoundary(
            boundary_id="memory:default",
            determinism=tlp_pb2.NONDETERMINISTIC,
            effect=tlp_pb2.READ,
        )
    )
    memory = make_event(
        lamport=2,
        body_type="memory_op",
        determinism=tlp_pb2.DETERMINISM_UNSPECIFIED,
        effect=tlp_pb2.READ,
    )

    facts = extract_facts([register, memory])
    assert facts.unspecified_boundaries == 0


def test_uninstrumented_network_detected():
    events = [make_event(lamport=1, body_type="uninstrumented_io")]
    assert extract_facts(events).uninstrumented_network_detected is True


def test_uninstrumented_network_not_detected_when_absent():
    events = [make_event(lamport=1, body_type="log")]
    assert extract_facts(events).uninstrumented_network_detected is False


def test_summary_to_public_dict_normalizes_list_fields():
    row = {
        "model_set": "gpt-4.1,gpt-4o",
        "tags": '["prod", "incident"]',
        "deductions": '[{"code": "CAPTURE_INCOMPLETE", "points": -15, "detail": "x"}]',
    }
    public = summary_to_public_dict(row)
    assert public["model_set"] == ["gpt-4.1", "gpt-4o"]
    assert public["tags"] == ["prod", "incident"]
    assert public["deductions"][0]["code"] == "CAPTURE_INCOMPLETE"


def test_summary_to_public_dict_defaults_missing_lists_to_empty():
    public = summary_to_public_dict({"model_set": None, "tags": None, "deductions": None})
    assert public["model_set"] == []
    assert public["tags"] == []
    assert public["deductions"] == []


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


# ---------------------------------------------------------------------------
# C2 regression, part 2 (SDK retro-record fix): feed the RECORD-fidelity event
# set a triggered retro-record flush now produces (workflow_start, step_start,
# step_end, workflow_end -- ALL capture_mode=RECORD, since the C2 fix rewrites
# the entire buffered trace to RECORD on flush, lifecycle events included)
# through finalize's fact extraction + scoring and assert the trace is no
# longer zeroed out.
#
# Design note: tracelens-server does not depend on tracelens-sdk (checked
# pyproject.toml for both packages: tracelens-sdk depends only on
# tracelens-core; tracelens-server depends only on tracelens-core; neither
# depends on the other), and tracelens-sdk's tests already own the SDK-level
# regression (test_sdk_retro.py's
# test_failure_trigger_flushes_the_whole_trace_as_record_fidelity_including_
# lifecycle). So rather than importing the SDK here (wrong dependency
# direction for a test-only need), this test constructs the event shape the
# SDK would produce directly via the existing `helpers.make_event` -- the
# same approach test_finalize_facts.py already uses everywhere else in this
# file -- with capture_mode=RECORD throughout, matching what a triggered
# retro flush now ships.
# ---------------------------------------------------------------------------


def test_c2_fully_record_trace_is_not_zeroed_and_has_start_checkpoint():
    from tracelens_core import score as score_mod

    trace_id = "trc-c2-retro-flush"
    workflow_start = make_event(
        trace_id=trace_id, lamport=1, body_type="workflow_start", capture_mode=tlp_pb2.RECORD
    )
    workflow_start.workflow_start.start_checkpoint_id = "ckpt-c2"
    events = [
        workflow_start,
        make_event(
            trace_id=trace_id,
            lamport=2,
            body_type="checkpoint",
            checkpoint_id="ckpt-c2",
            capture_mode=tlp_pb2.RECORD,
        ),
        make_event(
            trace_id=trace_id, lamport=3, body_type="step_start", capture_mode=tlp_pb2.RECORD
        ),
        make_event(trace_id=trace_id, lamport=4, body_type="step_end", capture_mode=tlp_pb2.RECORD),
        make_event(
            trace_id=trace_id, lamport=5, body_type="workflow_end", capture_mode=tlp_pb2.RECORD
        ),
    ]

    facts = extract_facts(events)
    assert facts.any_observe_mode is False
    assert facts.has_start_checkpoint is True

    score, band, _ = score_mod.compute(facts)
    assert score > 0
    assert band != score_mod.BAND_OBSERVE


def test_c2_single_observe_event_anywhere_zeroes_the_score():
    """Sanity converse: the C2 fix depends on NO event in the flushed set
    staying OBSERVE. If even one (e.g. a workflow_start that failed to get
    rewritten) is left at OBSERVE, the trace is correctly zeroed -- this
    guards against a regression where the rewrite is silently incomplete."""
    from tracelens_core import score as score_mod

    trace_id = "trc-c2-one-observe-leftover"
    events = [
        make_event(
            trace_id=trace_id, lamport=1, body_type="workflow_start", capture_mode=tlp_pb2.OBSERVE
        ),
        make_event(
            trace_id=trace_id, lamport=2, body_type="step_start", capture_mode=tlp_pb2.RECORD
        ),
        make_event(trace_id=trace_id, lamport=3, body_type="step_end", capture_mode=tlp_pb2.RECORD),
        make_event(
            trace_id=trace_id, lamport=4, body_type="workflow_end", capture_mode=tlp_pb2.RECORD
        ),
    ]

    facts = extract_facts(events)
    assert facts.any_observe_mode is True
    score, band, _ = score_mod.compute(facts)
    assert score == 0
    assert band == score_mod.BAND_OBSERVE
