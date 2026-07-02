"""Cost enrichment fixtures. Spec: SPEC_3_CAPTURE / SPEC_4_SERVER_DATA §12.

Resolution order and matching rules are load-bearing: exact > longest-prefix >
provider wildcard > None. Unknown models must resolve to None, never 0.0.
"""

import pytest
from tracelens_core.cost import compute_cost, load_table


def test_exact_match():
    cost = compute_cost("anthropic", "claude-sonnet-4-5", tokens_in=1_000_000, tokens_out=0)
    assert cost == pytest.approx(3.0)


def test_prefix_match_openai_snapshot():
    # "gpt-4o-2024-08-06" should resolve to the "gpt-4o" entry via longest-prefix match.
    cost = compute_cost("openai", "gpt-4o-2024-08-06", tokens_in=1_000_000, tokens_out=0)
    assert cost == pytest.approx(2.5)


def test_prefix_match_anthropic_snapshot():
    cost = compute_cost(
        "anthropic", "claude-sonnet-4-5-20250929", tokens_in=0, tokens_out=1_000_000
    )
    assert cost == pytest.approx(15.0)


def test_prefix_match_prefers_longest_key():
    # Ensure a shorter alternate prefix doesn't win over a more specific one.
    table = {
        "prov": {
            "model": {"input": 1.0, "output": 1.0},
            "model-x": {"input": 9.0, "output": 9.0},
        }
    }
    cost = compute_cost("prov", "model-x-snapshot", tokens_in=1_000_000, overrides=table)
    assert cost == pytest.approx(9.0)


def test_wildcard_local_provider_is_zero_cost():
    cost = compute_cost("ollama", "llama3.1:8b", tokens_in=1_000_000, tokens_out=1_000_000)
    assert cost == pytest.approx(0.0)


def test_vllm_wildcard_is_zero_cost():
    cost = compute_cost("vllm", "any-custom-model", tokens_in=500_000, tokens_out=500_000)
    assert cost == pytest.approx(0.0)


def test_unknown_model_returns_none_never_zero():
    assert compute_cost("anthropic", "totally-unknown-model") is None
    assert compute_cost("unknown-provider", "whatever") is None


def test_cached_token_math_exact():
    # gpt-4o: input=2.5, output=10.0, cached_input=1.25 (USD / 1M tokens).
    # 1000 input tokens total, 400 of them cached, 200 output tokens.
    cost = compute_cost(
        "openai",
        "gpt-4o",
        tokens_in=1000,
        tokens_out=200,
        tokens_cached=400,
    )
    expected = (600 / 1_000_000) * 2.5 + (400 / 1_000_000) * 1.25 + (200 / 1_000_000) * 10.0
    assert cost == pytest.approx(expected)
    assert cost == pytest.approx(0.004)


def test_cached_tokens_without_cached_rate_billed_as_normal_input():
    table = {
        "prov": {
            "model": {"input": 4.0, "output": 8.0},  # no cached_input key
        }
    }
    cost = compute_cost(
        "prov", "model", tokens_in=1_000_000, tokens_out=0, tokens_cached=500_000, overrides=table
    )
    # cached_input missing -> all input tokens (cached + normal) billed at input rate.
    assert cost == pytest.approx(4.0)


def test_overrides_take_precedence_over_packaged_table():
    overrides = {"anthropic": {"claude-sonnet-4-5": {"input": 1.0, "output": 2.0}}}
    cost = compute_cost(
        "anthropic",
        "claude-sonnet-4-5",
        tokens_in=1_000_000,
        tokens_out=1_000_000,
        overrides=overrides,
    )
    assert cost == pytest.approx(3.0)


def test_overrides_fall_through_to_packaged_table_when_provider_absent():
    overrides = {"someother": {"model": {"input": 1.0, "output": 1.0}}}
    cost = compute_cost("anthropic", "claude-sonnet-4-5", tokens_in=1_000_000, overrides=overrides)
    assert cost == pytest.approx(3.0)


def test_overrides_wildcard_respected():
    overrides = {"myprovider": {"*": {"input": 5.0, "output": 5.0}}}
    cost = compute_cost("myprovider", "some-model", tokens_in=1_000_000, overrides=overrides)
    assert cost == pytest.approx(5.0)


def test_zero_tokens_known_model_is_zero_cost():
    cost = compute_cost("anthropic", "claude-haiku-4-5", tokens_in=0, tokens_out=0)
    assert cost == pytest.approx(0.0)


def test_structural_every_entry_has_nonnegative_input_output_floats():
    table = load_table()
    for provider, models in table.items():
        if provider == "_meta":
            continue
        assert isinstance(models, dict)
        for model, entry in models.items():
            assert "input" in entry, f"{provider}/{model} missing input"
            assert "output" in entry, f"{provider}/{model} missing output"
            assert isinstance(entry["input"], (int, float))
            assert isinstance(entry["output"], (int, float))
            assert entry["input"] >= 0
            assert entry["output"] >= 0
            if "cached_input" in entry:
                assert isinstance(entry["cached_input"], (int, float))
                assert entry["cached_input"] >= 0


def test_meta_key_present_and_not_treated_as_provider():
    table = load_table()
    assert "_meta" in table
    assert "updated" in table["_meta"]
    assert "note" in table["_meta"]
