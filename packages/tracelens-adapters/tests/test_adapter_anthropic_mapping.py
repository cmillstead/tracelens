"""Unit tests for `tracelens_adapters.anthropic.mapping`.

These run without the real `anthropic` package installed. Inputs are plain
dicts shaped like Anthropic SDK `.model_dump()` payloads.
"""

from __future__ import annotations

import math

from tracelens_adapters.anthropic import mapping
from tracelens_core import canonical


def test_request_to_model_request_fields_with_tools_and_cache_flags():
    tool = {
        "name": "get_weather",
        "description": "Get weather",
        "input_schema": {
            "type": "object",
            "properties": {"location": {"type": "string"}},
            "required": ["location"],
        },
    }
    request = {
        "model": "claude-3-5-sonnet",
        "max_tokens": 256,
        "messages": [{"role": "user", "content": "weather?"}],
        "tools": [tool],
        "tool_choice": {"type": "tool", "name": "get_weather"},
        "temperature": 0.2,
        "top_k": 40,
        "metadata": {"user_id": "u-123"},
    }

    fields = mapping.request_to_model_request_fields(request)

    assert fields["provider"] == "anthropic"
    assert fields["model_alias"] == "claude-3-5-sonnet"
    assert fields["stream"] is False
    assert fields["params"]["max_tokens"] == 256
    assert fields["params"]["temperature"] == 0.2
    assert fields["params"]["top_k"] == 40
    assert fields["params"]["tool_choice"] == "tool:get_weather"
    assert fields["params"]["provider_flags"]["metadata"] == '{"user_id": "u-123"}'
    assert fields["tools_offered"] == [{"name": "get_weather", "schema": tool}]
    assert fields["call_input"]["stream"] is False


def test_request_to_model_request_fields_tool_choice_any_is_required():
    fields = mapping.request_to_model_request_fields(
        {"model": "claude", "messages": [], "max_tokens": 1, "tool_choice": {"type": "any"}}
    )
    assert fields["params"]["tool_choice"] == "required"


def test_response_to_model_response_fields_preserves_blocks_and_cache_usage():
    response = {
        "id": "msg_123",
        "model": "claude-3-5-sonnet-20241022",
        "role": "assistant",
        "content": [
            {"type": "text", "text": "Checking."},
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "get_weather",
                "input": {"location": "Boston"},
            },
        ],
        "stop_reason": "tool_use",
        "usage": {
            "input_tokens": 20,
            "output_tokens": 8,
            "cache_read_input_tokens": 11,
        },
    }

    fields = mapping.response_to_model_response_fields(response)

    assert fields["status"] == "success"
    assert fields["output_content"]["content"] == response["content"]
    assert fields["finish_reason"] == "tool_use"
    assert fields["model_snapshot"] == "claude-3-5-sonnet-20241022"
    assert fields["provider_response_id"] == "msg_123"
    assert fields["usage"] == {"tokens_in": 20, "tokens_out": 8, "tokens_cached": 11}
    assert fields["tool_calls"] == [
        {
            "tool_call_id": "toolu_1",
            "name": "get_weather",
            "arguments": {"location": "Boston"},
        }
    ]


def test_response_to_model_response_fields_missing_model_sets_unavailable_reason():
    fields = mapping.response_to_model_response_fields(
        {
            "id": "msg_no_model",
            "role": "assistant",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {},
        }
    )
    assert fields["model_snapshot"] == ""
    assert fields["snapshot_unavailable_reason"] == "provider_omitted_model_field"


def test_stream_accumulator_assembles_text_tool_use_and_cache_usage():
    acc = mapping.StreamAccumulator()

    acc.add_chunk(
        {
            "type": "message_start",
            "message": {
                "id": "msg_stream",
                "role": "assistant",
                "model": "claude-3-5-sonnet-20241022",
                "usage": {"input_tokens": 30, "cache_read_input_tokens": 7},
            },
        },
        now_ms=0.0,
    )
    acc.add_chunk(
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        now_ms=1.0,
    )
    assert (
        acc.add_chunk(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "Hello"},
            },
            now_ms=150.0,
        )[0]["delta_type"]
        == "text"
    )
    acc.add_chunk({"type": "content_block_stop", "index": 0}, now_ms=151.0)
    acc.add_chunk(
        {
            "type": "content_block_start",
            "index": 1,
            "content_block": {"type": "tool_use", "id": "toolu_1", "name": "get_weather"},
        },
        now_ms=152.0,
    )
    acc.add_chunk(
        {
            "type": "content_block_delta",
            "index": 1,
            "delta": {"type": "input_json_delta", "partial_json": '{"location":"Boston"}'},
        },
        now_ms=300.0,
    )
    acc.add_chunk({"type": "content_block_stop", "index": 1}, now_ms=301.0)
    acc.add_chunk(
        {
            "type": "message_delta",
            "delta": {"stop_reason": "tool_use"},
            "usage": {"output_tokens": 9},
        },
        now_ms=302.0,
    )

    final = acc.force_flush(now_ms=303.0)
    fields = acc.finalize()

    assert final["final"] is True
    assert final["cumulative_digest"] == canonical.digest_json(
        {
            "blocks": [
                {"type": "text", "text": "Hello"},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "get_weather",
                    "input": {"location": "Boston"},
                },
            ],
            "finish_reason": "tool_use",
            "usage": {"input_tokens": 30, "cache_read_input_tokens": 7, "output_tokens": 9},
        }
    )
    assert fields["finish_reason"] == "tool_use"
    assert fields["usage"] == {"tokens_in": 30, "tokens_out": 9, "tokens_cached": 7}
    assert fields["output_content"]["content"][0]["text"] == "Hello"
    assert fields["tool_calls"][0]["arguments"] == {"location": "Boston"}


def test_stream_digest_fallback_handles_non_json_values_without_crashing():
    digest = mapping._digest_json({"value": math.inf, "raw": object()})
    assert isinstance(digest, bytes)
    assert len(digest) == 32
