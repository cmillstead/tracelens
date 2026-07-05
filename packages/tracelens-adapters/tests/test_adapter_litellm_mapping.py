"""Unit tests for LiteLLM adapter pure mapping."""

from __future__ import annotations

from tracelens_adapters.litellm import mapping


def test_request_mapping_uses_provider_from_litellm_params_and_tools():
    fields = mapping.request_to_model_request_fields(
        {
            "model": "gpt-4o",
            "messages": [{"role": "user", "content": "hi"}],
            "litellm_params": {"custom_llm_provider": "openai"},
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "lookup",
                        "parameters": {"type": "object"},
                    },
                }
            ],
            "max_tokens": 64,
        }
    )

    assert fields["boundary_id"] == "model:litellm.completion"
    assert fields["provider"] == "openai"
    assert fields["model_alias"] == "gpt-4o"
    assert fields["params"]["temperature"] == 1.0
    assert fields["params"]["max_tokens"] == 64
    assert fields["tools_offered"][0]["name"] == "lookup"


def test_request_mapping_redacts_secret_shaped_kwargs_and_omits_them_from_provider_flags():
    fields = mapping.request_to_model_request_fields(
        {
            "model": "gpt-4o",
            "messages": [],
            "api_key": "sk-secret",
            "litellm_params": {
                "custom_llm_provider": "openai",
                "headers": {"authorization": "Bearer secret"},
            },
            "metadata": {"b": 2, "a": 1},
        }
    )

    assert fields["call_input"]["api_key"] == "<redacted>"
    assert fields["call_input"]["litellm_params"]["headers"] == "<redacted>"
    assert "api_key" not in fields["params"]["provider_flags"]
    assert fields["params"]["provider_flags"]["metadata"] == '{"a":1,"b":2}'


def test_response_mapping_reads_openai_compatible_usage_and_tool_calls():
    fields = mapping.response_to_model_response_fields(
        {
            "id": "chatcmpl-litellm",
            "model": "gpt-4o-2024-08-06",
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "function": {
                                    "name": "lookup",
                                    "arguments": '{"query": "trace"}',
                                },
                            }
                        ],
                    },
                }
            ],
            "usage": {
                "prompt_tokens": 9,
                "completion_tokens": 3,
                "prompt_tokens_details": {"cached_tokens": 2},
            },
        }
    )

    assert fields["status"] == "success"
    assert fields["finish_reason"] == "tool_calls"
    assert fields["usage"] == {"tokens_in": 9, "tokens_out": 3, "tokens_cached": 2}
    assert fields["tool_calls"][0]["arguments"] == {"query": "trace"}


def test_router_mapping_from_fallback_metadata_includes_retry_index():
    fields = mapping.router_decision_fields(
        {
            "model": "primary-model",
            "litellm_params": {
                "custom_llm_provider": "openai",
                "fallbacks": [{"model": "backup-model", "provider": "anthropic"}],
                "retry_index": 1,
            },
        }
    )

    assert fields is not None
    assert fields["boundary_id"] == "router:litellm.fallbacks"
    assert fields["strategy"] == "rule"
    assert fields["chosen"] == "primary-model"
    assert [a["option"] for a in fields["alternatives"]] == ["primary-model", "backup-model"]
    assert fields["attributes"]["retry_index"] == 1


def test_router_mapping_absent_without_fallbacks_or_retry():
    assert mapping.router_decision_fields({"model": "gpt-4o"}) is None
