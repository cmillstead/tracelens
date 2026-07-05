"""S1.6 Anthropic adapter demo against a bundled fake Anthropic client.

This is both a runnable example and the source of
`examples/golden/anthropic.jsonl`.
"""

from __future__ import annotations

from pathlib import Path

import tracelens
from fake_anthropic import install_fake_anthropic_module, uninstall_fake_anthropic_module
from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports.file import FileTransport
from tracelens_adapters.anthropic import AnthropicAdapter

OUT_DIR = Path(__file__).parent / "out_spool"


def _init_record_mode(out_dir: Path) -> None:
    tracelens.init(project="anthropic-demo", mode="record", transport="none")
    cfg = Config(project="anthropic-demo", mode="record", transport="none", flush_interval_s=0.05)
    client = Client(cfg, transport=FileTransport(spool_dir=out_dir))
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def main(out_dir: Path | None = None) -> str:
    out_dir = out_dir if out_dir is not None else OUT_DIR

    install_fake_anthropic_module()
    adapter = AnthropicAdapter()

    try:
        _init_record_mode(out_dir)
        adapter.install()

        import anthropic

        client = anthropic.resources.messages.Messages()

        with tracelens.workflow(
            "anthropic-demo", input={"user_msg": "hello, then check the weather"}
        ) as wf:
            with tracelens.step(
                "greet",
                input={"prompt": "hello"},
                determinism="deterministic",
                effect="pure",
            ) as s1:
                greet_response = client.create(
                    model="claude-3-5-sonnet",
                    max_tokens=128,
                    messages=[{"role": "user", "content": "hello"}],
                )
                s1.set_output({"content": greet_response.content})

            with tracelens.step(
                "check-weather",
                input={"prompt": "what's the weather in San Francisco?"},
                determinism="deterministic",
                effect="pure",
            ) as s2:
                stream = client.create(
                    model="claude-3-5-sonnet",
                    max_tokens=256,
                    messages=[{"role": "user", "content": "what's the weather?"}],
                    tools=[
                        {
                            "name": "get_weather",
                            "description": "Get the current weather for a location",
                            "input_schema": {
                                "type": "object",
                                "properties": {"location": {"type": "string"}},
                                "required": ["location"],
                            },
                        }
                    ],
                    stream=True,
                )
                text_parts = []
                for event in stream:
                    if event.type != "content_block_delta":
                        continue
                    if event.delta.type == "text_delta":
                        text_parts.append(event.delta.text)
                s2.set_output({"streamed_content": "".join(text_parts)})

            wf.set_output({"status": "ok"})

        tracelens.flush(timeout_s=5.0)
        return wf.trace_id
    finally:
        adapter.uninstall()
        uninstall_fake_anthropic_module()
        tracelens.shutdown()


if __name__ == "__main__":
    trace_id = main()
    print(f"trace_id={trace_id}")
    print(f"output_dir={OUT_DIR}")
