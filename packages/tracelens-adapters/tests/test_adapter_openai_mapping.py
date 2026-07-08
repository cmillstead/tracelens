"""Unit tests for `tracelens_adapters.openai.mapping`'s pure functions.

Spec: SPEC_3 §11 row 1 (normative mapping); milestone S1.6 CONSTRAINT: these
tests run WITHOUT the `openai` package installed — `mapping.py` takes/returns
plain dicts shaped exactly like openai v1 API objects (`.model_dump()`
output), never touching the real SDK.
"""

from __future__ import annotations

import math

from tracelens_adapters.openai import mapping
from tracelens_core import canonical

# ---------------------------------------------------------------------------
# resolve_request_params / request_to_model_request_fields
# ---------------------------------------------------------------------------


def test_resolve_request_params_applies_client_defaults():
    request = {"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]}
    resolved = mapping.resolve_request_params(request)
    assert resolved["temperature"] == 1.0
    assert resolved["top_p"] == 1.0
    assert resolved["stream"] is False
    assert resolved["frequency_penalty"] == 0.0
    assert resolved["presence_penalty"] == 0.0
    assert resolved["model"] == "gpt-4o"


def test_resolve_request_params_caller_value_wins():
    request = {"model": "gpt-4o", "temperature": 0.2}
    resolved = mapping.resolve_request_params(request)
    assert resolved["temperature"] == 0.2


def test_request_to_model_request_fields_non_streaming_with_tools():
    request = {
        "model": "gpt-4o",
        "messages": [{"role": "user", "content": "What's the weather in Boston?"}],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Get the weather for a location",
                    "parameters": {
                        "type": "object",
                        "properties": {"location": {"type": "string"}},
                        "required": ["location"],
                    },
                },
            }
        ],
        "tool_choice": "auto",
        "temperature": 0.5,
        "max_tokens": 256,
        "seed": 42,
        "stream": False,
    }
    fields = mapping.request_to_model_request_fields(request)

    assert fields["provider"] == "openai"
    assert fields["model_alias"] == "gpt-4o"
    assert fields["stream"] is False
    assert fields["seed"] == 42
    assert fields["params"]["temperature"] == 0.5
    assert fields["params"]["max_tokens"] == 256
    assert fields["params"]["tool_choice"] == "auto"

    assert len(fields["tools_offered"]) == 1
    tool = fields["tools_offered"][0]
    assert tool["name"] == "get_weather"
    assert tool["schema"]["name"] == "get_weather"
    assert tool["schema"]["parameters"]["properties"]["location"]["type"] == "string"

    # full resolved request captured verbatim as call_input
    assert fields["call_input"]["model"] == "gpt-4o"
    assert fields["call_input"]["messages"] == request["messages"]


def test_request_to_model_request_fields_named_tool_choice():
    request = {
        "model": "gpt-4o",
        "messages": [],
        "tool_choice": {"type": "function", "function": {"name": "get_weather"}},
    }
    fields = mapping.request_to_model_request_fields(request)
    assert fields["params"]["tool_choice"] == "tool:get_weather"


def test_request_to_model_request_fields_provider_flags_capture_unknown_kwargs():
    request = {"model": "gpt-4o", "messages": [], "logprobs": True, "user": "u-123"}
    fields = mapping.request_to_model_request_fields(request)
    assert fields["params"]["provider_flags"]["user"] == "u-123"
    assert fields["params"]["provider_flags"]["logprobs"] == "true"


def test_request_to_model_request_fields_stream_flag_true():
    request = {"model": "gpt-4o", "messages": [], "stream": True}
    fields = mapping.request_to_model_request_fields(request)
    assert fields["stream"] is True


def test_responses_request_to_model_request_fields_maps_tools_and_max_output_tokens():
    request = {
        "model": "gpt-4o",
        "input": [{"role": "user", "content": "hi"}],
        "max_output_tokens": 128,
        "tools": [
            {
                "type": "function",
                "name": "lookup",
                "parameters": {"type": "object"},
            }
        ],
        "tool_choice": {"type": "function", "name": "lookup"},
    }
    fields = mapping.responses_request_to_model_request_fields(request)

    assert fields["boundary_id"] == "model:openai.responses"
    assert fields["model_alias"] == "gpt-4o"
    assert fields["params"]["max_tokens"] == 128
    assert fields["params"]["tool_choice"] == "tool:lookup"
    assert fields["tools_offered"][0]["name"] == "lookup"
    assert fields["call_input"]["input"] == request["input"]


# ---------------------------------------------------------------------------
# response_to_model_response_fields (non-streaming)
# ---------------------------------------------------------------------------


def test_response_to_model_response_fields_plain_content():
    response = {
        "id": "chatcmpl-abc123",
        "model": "gpt-4o-2024-08-06",
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "Hello there!"},
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "prompt_tokens_details": {"cached_tokens": 0},
        },
    }
    fields = mapping.response_to_model_response_fields(response)

    assert fields["status"] == "success"
    assert fields["finish_reason"] == "stop"
    assert fields["output_content"]["content"] == "Hello there!"
    assert fields["model_snapshot"] == "gpt-4o-2024-08-06"
    assert fields["snapshot_unavailable_reason"] == ""
    assert fields["provider_response_id"] == "chatcmpl-abc123"
    assert fields["usage"] == {"tokens_in": 10, "tokens_out": 5, "tokens_cached": 0}
    assert fields["tool_calls"] == []


def test_response_to_model_response_fields_with_tool_calls():
    response = {
        "id": "chatcmpl-tool1",
        "model": "gpt-4o-2024-08-06",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_abc",
                            "type": "function",
                            "function": {
                                "name": "get_weather",
                                "arguments": '{"location": "Boston"}',
                            },
                        }
                    ],
                },
            }
        ],
        "usage": {
            "prompt_tokens": 20,
            "completion_tokens": 8,
            "prompt_tokens_details": {"cached_tokens": 15},
        },
    }
    fields = mapping.response_to_model_response_fields(response)

    assert fields["finish_reason"] == "tool_calls"
    assert len(fields["tool_calls"]) == 1
    tc = fields["tool_calls"][0]
    assert tc["tool_call_id"] == "call_abc"
    assert tc["name"] == "get_weather"
    assert tc["arguments"] == {"location": "Boston"}
    assert fields["usage"]["tokens_cached"] == 15


def test_response_to_model_response_fields_missing_model_triggers_snapshot_unavailable():
    response = {
        "id": "chatcmpl-noalias",
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "hi"}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }
    fields = mapping.response_to_model_response_fields(response)
    assert fields["model_snapshot"] == ""
    assert fields["snapshot_unavailable_reason"] == "provider_omitted_model_field"


def test_response_to_model_response_fields_malformed_tool_call_arguments_falls_back_to_raw_string():
    response = {
        "id": "chatcmpl-bad-json",
        "model": "gpt-4o",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "function": {"name": "f", "arguments": "not-json{"},
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }
    fields = mapping.response_to_model_response_fields(response)
    assert fields["tool_calls"][0]["arguments"] == "not-json{"


def test_responses_response_to_model_response_fields_maps_output_usage_and_function_calls():
    response = {
        "id": "resp_123",
        "model": "gpt-4o-2024-08-06",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": "hello"}],
            },
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "lookup",
                "arguments": '{"query": "trace"}',
            },
        ],
        "output_text": "hello",
        "usage": {
            "input_tokens": 7,
            "output_tokens": 2,
            "input_tokens_details": {"cached_tokens": 1},
        },
    }
    fields = mapping.responses_response_to_model_response_fields(response)

    assert fields["status"] == "success"
    assert fields["finish_reason"] == "completed"
    assert fields["output_content"]["output_text"] == "hello"
    assert fields["usage"] == {"tokens_in": 7, "tokens_out": 2, "tokens_cached": 1}
    assert fields["tool_calls"][0]["tool_call_id"] == "call_1"
    assert fields["tool_calls"][0]["arguments"] == {"query": "trace"}


def test_responses_response_to_model_response_fields_marks_incomplete_as_error():
    fields = mapping.responses_response_to_model_response_fields(
        {
            "id": "resp_incomplete",
            "model": "gpt-4o-2024-08-06",
            "status": "incomplete",
            "output": [],
            "usage": {"input_tokens": 7, "output_tokens": 0},
        }
    )

    assert fields["status"] == "error"
    assert fields["finish_reason"] == "incomplete"


# ---------------------------------------------------------------------------
# error_to_model_response_fields
# ---------------------------------------------------------------------------


def test_error_to_model_response_fields_from_dict():
    error = {"type": "RateLimitError", "message": "rate limited", "http_status": 429}
    fields = mapping.error_to_model_response_fields(error)
    assert fields["status"] == "error"
    assert fields["error"]["type"] == "RateLimitError"
    assert fields["error"]["http_status"] == 429
    assert fields["finish_reason"] == "error"
    assert fields["snapshot_unavailable_reason"] == "request_failed_before_response"


def test_error_to_model_response_fields_from_exception_instance():
    class FakeRateLimitError(Exception):
        status_code = 429

    exc = FakeRateLimitError("slow down")
    fields = mapping.error_to_model_response_fields(exc)
    assert fields["status"] == "error"
    assert fields["error"]["type"] == "FakeRateLimitError"
    assert fields["error"]["message"] == "slow down"
    assert fields["error"]["http_status"] == 429
    assert fields["error"]["retryable"] is True


def test_error_to_model_response_fields_non_retryable_4xx():
    class FakeBadRequestError(Exception):
        status_code = 400

    fields = mapping.error_to_model_response_fields(FakeBadRequestError("bad request"))
    assert fields["error"]["retryable"] is False


# ---------------------------------------------------------------------------
# StreamAccumulator: chunk sequence incl. tool-call argument deltas, coalescing
# ---------------------------------------------------------------------------


def _content_chunk(
    text: str, *, model: str = "gpt-4o-2024-08-06", cid: str = "chatcmpl-s1"
) -> dict:
    return {
        "id": cid,
        "model": model,
        "choices": [{"delta": {"content": text}, "finish_reason": None}],
    }


def test_stream_accumulator_coalesces_small_fast_deltas_into_one_chunk_event():
    acc = mapping.StreamAccumulator()
    t0 = 1_000.0
    emitted = []
    # Several small, fast (well under 100ms/4KiB) content deltas should NOT
    # each produce their own emitted ModelStreamChunk -- they coalesce.
    for i, piece in enumerate(["Hel", "lo ", "wor", "ld"]):
        emitted.extend(acc.add_chunk(_content_chunk(piece), now_ms=t0 + i))
    assert emitted == [], "small/fast deltas must coalesce, not emit per-chunk"

    final_chunk = acc.force_flush(now_ms=t0 + 4)
    assert final_chunk["final"] is True
    assert final_chunk["ordinal"] == 0

    fields = acc.finalize()
    assert fields["output_content"]["content"] == "Hello world"
    assert fields["model_snapshot"] == "gpt-4o-2024-08-06"
    assert fields["provider_response_id"] == "chatcmpl-s1"


def test_stream_accumulator_flushes_at_100ms_elapsed():
    acc = mapping.StreamAccumulator()
    t0 = 0.0
    emitted = acc.add_chunk(_content_chunk("a"), now_ms=t0)
    assert emitted == []
    # 150ms later: elapsed since last flush exceeds COALESCE_MS -> flush now.
    emitted = acc.add_chunk(_content_chunk("b"), now_ms=t0 + 150)
    assert len(emitted) == 1
    assert emitted[0]["ordinal"] == 0
    assert emitted[0]["delta_type"] == "content"
    assert emitted[0]["final"] is False
    assert emitted[0]["cumulative_digest"] == canonical.digest_json(
        {"content": "ab", "tool_calls": []}
    )


def test_stream_accumulator_flushes_at_4kib_accumulated():
    acc = mapping.StreamAccumulator()
    t0 = 0.0
    big_piece = "x" * (mapping.COALESCE_BYTES + 10)
    emitted = acc.add_chunk(_content_chunk(big_piece), now_ms=t0)
    assert len(emitted) == 1
    assert emitted[0]["ordinal"] == 0


def test_stream_accumulator_tool_call_argument_deltas():
    acc = mapping.StreamAccumulator()
    t0 = 0.0
    chunk1 = {
        "id": "chatcmpl-tool-stream",
        "model": "gpt-4o-2024-08-06",
        "choices": [
            {
                "delta": {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "function": {"name": "get_weather", "arguments": ""},
                        }
                    ]
                },
                "finish_reason": None,
            }
        ],
    }
    chunk2 = {
        "choices": [
            {
                "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '{"location":'}}]},
                "finish_reason": None,
            }
        ]
    }
    chunk3 = {
        "choices": [
            {
                "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"Boston"}'}}]},
                "finish_reason": "tool_calls",
            }
        ]
    }

    acc.add_chunk(chunk1, now_ms=t0)
    acc.add_chunk(chunk2, now_ms=t0 + 200)  # forces a flush (elapsed > 100ms)
    acc.add_chunk(chunk3, now_ms=t0 + 210)

    fields = acc.finalize()
    assert fields["finish_reason"] == "tool_calls"
    assert len(fields["tool_calls"]) == 1
    tc = fields["tool_calls"][0]
    assert tc["tool_call_id"] == "call_1"
    assert tc["name"] == "get_weather"
    assert tc["arguments"] == {"location": "Boston"}


def test_stream_accumulator_tool_call_digest_material_is_ordered_by_index():
    acc = mapping.StreamAccumulator()
    acc.add_chunk(
        {
            "id": "chatcmpl-tool-stream",
            "model": "gpt-4o-2024-08-06",
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 2,
                                "id": "call_b",
                                "function": {"name": "second", "arguments": "{}"},
                            },
                            {
                                "index": 1,
                                "id": "call_a",
                                "function": {"name": "first", "arguments": "{}"},
                            },
                        ]
                    },
                    "finish_reason": None,
                }
            ],
        },
        now_ms=0.0,
    )

    final_chunk = acc.force_flush(now_ms=1.0)
    assert final_chunk["cumulative_digest"] == canonical.digest_json(
        {
            "content": "",
            "tool_calls": [
                {"id": "call_a", "name": "first", "arguments": "{}", "index": 1},
                {"id": "call_b", "name": "second", "arguments": "{}", "index": 2},
            ],
        }
    )


def test_stream_digest_fallback_handles_non_json_values_without_crashing():
    digest = mapping._digest_json({"value": math.nan, "raw": object()})
    assert isinstance(digest, bytes)
    assert len(digest) == 32


def test_stream_accumulator_captures_usage_from_final_chunk():
    acc = mapping.StreamAccumulator()
    chunk_with_usage = {
        "id": "chatcmpl-usage",
        "model": "gpt-4o-2024-08-06",
        "choices": [],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 6,
            "prompt_tokens_details": {"cached_tokens": 4},
        },
    }
    acc.add_chunk(_content_chunk("hi"), now_ms=0.0)
    acc.add_chunk(chunk_with_usage, now_ms=1.0)
    fields = acc.finalize()
    assert fields["usage"] == {"tokens_in": 12, "tokens_out": 6, "tokens_cached": 4}


def test_responses_stream_accumulator_reconciles_function_call_delta_and_done_keys():
    acc = mapping.ResponsesStreamAccumulator()
    emitted = acc.add_chunk(
        {
            "type": "response.function_call_arguments.delta",
            "output_index": 2,
            "call_id": "call_1",
            "name": "lookup",
            "delta": '{"query":',
        },
        now_ms=0.0,
    )
    assert emitted[0]["cumulative_digest"] == canonical.digest_json(
        {
            "text": "",
            "function_calls": {
                "call_1": {
                    "id": "",
                    "call_id": "call_1",
                    "name": "lookup",
                    "arguments": '{"query":',
                    "output_index": 2,
                }
            },
        }
    )
    acc.add_chunk(
        {
            "type": "response.function_call_arguments.delta",
            "output_index": 2,
            "call_id": "call_1",
            "delta": '"trace"}',
        },
        now_ms=1.0,
    )
    acc.add_chunk(
        {
            "type": "response.output_item.done",
            "output_index": 2,
            "item": {
                "type": "function_call",
                "id": "fc_1",
                "call_id": "call_1",
                "name": "lookup",
                "arguments": '{"query":"trace"}',
            },
        },
        now_ms=2.0,
    )

    fields = acc.finalize()

    assert len(fields["tool_calls"]) == 1
    assert fields["tool_calls"][0]["tool_call_id"] == "call_1"
    assert fields["tool_calls"][0]["arguments"] == {"query": "trace"}
    function_outputs = [
        item for item in fields["output_content"]["output"] if item["type"] == "function_call"
    ]
    assert len(function_outputs) == 1


def test_stream_accumulator_ttft_is_first_chunk_timestamp():
    acc = mapping.StreamAccumulator()
    acc.add_chunk(_content_chunk("a"), now_ms=500.0)
    assert acc.ttft_ms == 500.0


def test_stream_accumulator_no_model_snapshot_sets_unavailable_reason():
    acc = mapping.StreamAccumulator()
    acc.add_chunk({"choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}]}, now_ms=0.0)
    fields = acc.finalize()
    assert fields["model_snapshot"] == ""
    assert fields["snapshot_unavailable_reason"] == "provider_omitted_model_field"
