"""Never-raise contract (CLAUDE.md rule 12 / AdapterBase docstring): if the
mapping/emission internals explode for any reason, the host's real
`openai.chat.completions.create(...)` call must still return normally (or
propagate the HOST's own exception unmodified) — tracelens capture failures
must never surface to, or alter the behavior of, the wrapped application.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest
import tracelens
from tracelens.client import Client
from tracelens.config import Config


class _BoomTransport:
    def send(self, batch):  # pragma: no cover - should never be reached meaningfully
        pass


def _init_inert() -> None:
    cfg = Config(project="never-raise-test", transport="none", flush_interval_s=0.02)
    client = Client(cfg, transport=_BoomTransport())
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def teardown_function() -> None:
    tracelens.shutdown()
    for mod in (
        "openai.resources.chat.completions",
        "openai.resources.chat",
        "openai.resources",
        "openai",
    ):
        sys.modules.pop(mod, None)


class _FakeCompletions:
    def create(self, **kwargs):
        return SimpleNamespace(
            id="chatcmpl-x",
            model="gpt-4o-2024-08-06",
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(role="assistant", content="ok", tool_calls=None),
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, prompt_tokens_details=None),
        )


class _FakeAsyncCompletions:
    async def create(self, **kwargs):
        return SimpleNamespace(id="x", model="m", choices=[], usage=None)


def _install_fake_openai() -> None:
    openai_mod = types.ModuleType("openai")
    resources_mod = types.ModuleType("openai.resources")
    chat_mod = types.ModuleType("openai.resources.chat")
    completions_mod = types.ModuleType("openai.resources.chat.completions")
    completions_mod.Completions = _FakeCompletions
    completions_mod.AsyncCompletions = _FakeAsyncCompletions
    openai_mod.resources = resources_mod
    resources_mod.chat = chat_mod
    chat_mod.completions = completions_mod
    sys.modules["openai"] = openai_mod
    sys.modules["openai.resources"] = resources_mod
    sys.modules["openai.resources.chat"] = chat_mod
    sys.modules["openai.resources.chat.completions"] = completions_mod


def test_mapping_explosion_does_not_prevent_host_call_from_returning(monkeypatch):
    from tracelens_adapters.openai import OpenAIAdapter, mapping

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    _init_inert()

    def _boom(*args, **kwargs):
        raise RuntimeError("mapping exploded")

    monkeypatch.setattr(mapping, "request_to_model_request_fields", _boom)
    monkeypatch.setattr(mapping, "response_to_model_response_fields", _boom)

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        # Must NOT raise despite both mapping functions blowing up internally.
        result = client.create(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])
        assert result.choices[0].message.content == "ok"
    finally:
        adapter.uninstall()


def test_emit_body_explosion_does_not_prevent_host_call_from_returning(monkeypatch):
    from tracelens_adapters.openai import OpenAIAdapter

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    _init_inert()

    def _boom(*args, **kwargs):
        raise RuntimeError("emit exploded")

    monkeypatch.setattr(tracelens, "_emit_body", _boom)

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        result = client.create(model="gpt-4o", messages=[])
        assert result.id == "chatcmpl-x"
    finally:
        adapter.uninstall()


def test_stream_chunk_mapping_explosion_does_not_break_iteration(monkeypatch):
    from tracelens_adapters.openai import OpenAIAdapter, mapping

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    class _StreamingCompletions:
        def create(self, **kwargs):
            def _chunk(content):
                delta = SimpleNamespace(content=content, tool_calls=None)
                choice = SimpleNamespace(delta=delta, finish_reason=None)
                return SimpleNamespace(id="s1", model="gpt-4o", choices=[choice], usage=None)

            return iter([_chunk("a"), _chunk("b")])

    completions_mod.Completions = _StreamingCompletions

    _init_inert()

    original_add_chunk = mapping.StreamAccumulator.add_chunk

    def _boom(self, *args, **kwargs):
        raise RuntimeError("chunk mapping exploded")

    monkeypatch.setattr(mapping.StreamAccumulator, "add_chunk", _boom)

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        stream = client.create(model="gpt-4o", messages=[], stream=True)
        collected = list(stream)  # must not raise despite chunk mapping exploding
        assert len(collected) == 2
    finally:
        monkeypatch.setattr(mapping.StreamAccumulator, "add_chunk", original_add_chunk)
        adapter.uninstall()


def test_host_exception_still_propagates_unmodified(monkeypatch):
    """The never-raise contract protects the host from OUR bugs, not from the
    host's OWN errors (CLAUDE.md rule 12 / workflow()'s docstring makes this
    same distinction) -- a real API error from the wrapped call must still
    propagate to the caller."""
    from tracelens_adapters.openai import OpenAIAdapter, mapping

    _install_fake_openai()
    import openai.resources.chat.completions as completions_mod

    class _RaisingCompletions:
        def create(self, **kwargs):
            raise ValueError("host's own real error")

    completions_mod.Completions = _RaisingCompletions

    _init_inert()

    def _boom(*args, **kwargs):
        raise RuntimeError("error-path mapping exploded too")

    monkeypatch.setattr(mapping, "error_to_model_response_fields", _boom)

    adapter = OpenAIAdapter()
    try:
        adapter.install()
        client = completions_mod.Completions()
        with pytest.raises(ValueError, match="host's own real error"):
            client.create(model="gpt-4o", messages=[])
    finally:
        adapter.uninstall()
