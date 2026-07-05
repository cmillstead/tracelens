"""S1.6 openai adapter demo: a two-call workflow (one plain completion, one
streaming call with a tool call) against a bundled FAKE openai client
(`fake_openai.py` — stands in for recorded cassettes until vcrpy cassettes
land; see that module's docstring). This is both the adapter's runnable
example (docs/adapters.md's "Definition of done" #2) and the source of the
golden fixture `examples/golden/openai.jsonl` (scripts/golden.py).

Run: `cd examples/openai_demo && uv run python app.py` from repo root, with
`export UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/tmp/tl-venv` set first.

Boundary instrumentation (CLAUDE.md's "S1.4 known polish item": UNSPECIFIED
boundaries cost -2 each): the workflow/step calls below all declare explicit
determinism/effect rather than relying on step()'s NONDET/EXTERNAL fail-safe
default, so this demo models good instrumentation end-to-end, not just at the
model boundary (which the adapter itself always classes NONDETERMINISTIC/
EXTERNAL per SPEC_2 §7.2's `model` row — that one is correct as-is, not
UNSPECIFIED).
"""

from __future__ import annotations

from pathlib import Path

import tracelens
from fake_openai import install_fake_openai_module, uninstall_fake_openai_module
from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports.file import FileTransport
from tracelens_adapters.openai import OpenAIAdapter

OUT_DIR = Path(__file__).parent / "out_spool"


def _init_record_mode(out_dir: Path) -> None:
    """Same file-spool seam `examples/record_demo/app.py` uses (see that
    module's docstring for why: `tracelens.init()`'s own transport factory
    has no `spool_dir=` kwarg, so this constructs a `Client` directly and
    installs it into the module singleton state)."""
    tracelens.init(project="openai-demo", mode="record", transport="none")
    cfg = Config(project="openai-demo", mode="record", transport="none", flush_interval_s=0.05)
    client = Client(cfg, transport=FileTransport(spool_dir=out_dir))
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def main(out_dir: Path | None = None) -> str:
    """Runs the demo workflow end-to-end. Returns the emitted trace_id."""
    out_dir = out_dir if out_dir is not None else OUT_DIR

    install_fake_openai_module()
    adapter = OpenAIAdapter()

    try:
        _init_record_mode(out_dir)
        adapter.install()

        import openai

        client = openai.resources.chat.completions.Completions()
        responses_client = openai.resources.responses.Responses()

        with tracelens.workflow(
            "openai-demo", input={"user_msg": "hello, then check the weather"}
        ) as wf:
            # Step 1: a plain, non-streaming completion. determinism/effect
            # declared explicitly (DETERMINISM_UNSPECIFIED/EFFECT_UNSPECIFIED
            # would cost -2 as an "UNSPECIFIED boundary" per CLAUDE.md's Key
            # Numbers) -- this step is a thin, side-effect-free orchestration
            # wrapper around the (separately, correctly NONDET/EXTERNAL-classed)
            # model call, so it is itself DETERMINISTIC/PURE.
            with tracelens.step(
                "greet",
                input={"prompt": "hello"},
                determinism="deterministic",
                effect="pure",
            ) as s1:
                greet_response = client.create(
                    model="gpt-4o",
                    messages=[{"role": "user", "content": "hello"}],
                    temperature=0.2,
                )
                s1.set_output({"content": greet_response.choices[0].message.content})

            # Step 2: a streaming completion that also emits a tool call.
            with tracelens.step(
                "check-weather",
                input={"prompt": "what's the weather in San Francisco?"},
                determinism="deterministic",
                effect="pure",
            ) as s2:
                stream = client.create(
                    model="gpt-4o",
                    messages=[{"role": "user", "content": "what's the weather in San Francisco?"}],
                    tools=[
                        {
                            "type": "function",
                            "function": {
                                "name": "get_weather",
                                "description": "Get the current weather for a location",
                                "parameters": {
                                    "type": "object",
                                    "properties": {"location": {"type": "string"}},
                                    "required": ["location"],
                                },
                            },
                        }
                    ],
                    stream=True,
                )
                collected_content = []
                for chunk in stream:
                    delta = chunk.choices[0].delta if chunk.choices else None
                    if delta is not None and delta.content:
                        collected_content.append(delta.content)
                s2.set_output({"streamed_content": "".join(collected_content)})

            with tracelens.step(
                "responses-hello",
                input={"prompt": "say hello through responses"},
                determinism="deterministic",
                effect="pure",
            ) as s3:
                responses_result = responses_client.create(
                    model="gpt-4o",
                    input=[{"role": "user", "content": "say hello"}],
                    max_output_tokens=64,
                )
                s3.set_output({"content": responses_result.output_text})

            wf.set_output({"status": "ok"})

        tracelens.flush(timeout_s=5.0)
        return wf.trace_id
    finally:
        adapter.uninstall()
        uninstall_fake_openai_module()
        tracelens.shutdown()


if __name__ == "__main__":
    trace_id = main()
    print(f"trace_id={trace_id}")
    print(f"output_dir={OUT_DIR}")
