"""tracelens.instrument()/uninstrument() adapter registry scaffolding. Spec:
SPEC_3 §9.1 `tracelens.instrument("openai", "anthropic", "langgraph")`.
"""

from __future__ import annotations

import pytest
import tracelens
from tracelens.integrations import noop


def teardown_function() -> None:
    if noop.is_installed():
        tracelens.uninstrument("noop")
    tracelens.uninstrument("openai")
    tracelens.uninstrument("anthropic")
    tracelens.uninstrument("litellm")
    tracelens.uninstrument("langgraph")


def test_instrument_unknown_adapter_raises_value_error():
    with pytest.raises(ValueError):
        tracelens.instrument("not-a-real-adapter")


def test_uninstrument_unknown_adapter_raises_value_error():
    with pytest.raises(ValueError):
        tracelens.uninstrument("not-a-real-adapter")


def test_instrument_noop_toggles_module_flag():
    assert noop.is_installed() is False
    tracelens.instrument("noop")
    assert noop.is_installed() is True
    tracelens.uninstrument("noop")
    assert noop.is_installed() is False


def test_instrument_is_idempotent():
    tracelens.instrument("noop")
    tracelens.instrument("noop")  # second call: no-op, doesn't raise
    assert noop.is_installed() is True
    tracelens.uninstrument("noop")


def test_uninstrument_when_not_installed_is_a_noop():
    assert noop.is_installed() is False
    tracelens.uninstrument("noop")  # no-op, doesn't raise
    assert noop.is_installed() is False


def test_openai_is_public_optional_adapter_name():
    # The provider SDK may not be installed in this workspace; the public
    # TraceLens adapter name should still be recognized and degrade safely.
    tracelens.instrument("openai")
    tracelens.uninstrument("openai")


def test_anthropic_is_public_optional_adapter_name():
    # The provider SDK may not be installed in this workspace; the public
    # TraceLens adapter name should still be recognized and degrade safely.
    tracelens.instrument("anthropic")
    tracelens.uninstrument("anthropic")


def test_litellm_is_public_optional_adapter_name():
    # The provider SDK may not be installed in this workspace; the public
    # TraceLens adapter name should still be recognized and degrade safely.
    tracelens.instrument("litellm")
    tracelens.uninstrument("litellm")


def test_langgraph_is_public_optional_adapter_name():
    # The provider SDK may not be installed in this workspace; the public
    # TraceLens adapter name should still be recognized and degrade safely.
    tracelens.instrument("langgraph")
    tracelens.uninstrument("langgraph")
