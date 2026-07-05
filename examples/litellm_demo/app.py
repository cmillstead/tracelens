"""S1.6 LiteLLM adapter demo against a bundled fake LiteLLM module.

This is both a runnable example and the source of
`examples/golden/litellm.jsonl`.
"""

from __future__ import annotations

from pathlib import Path

import tracelens
from fake_litellm import install_fake_litellm_module, uninstall_fake_litellm_module
from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports.file import FileTransport
from tracelens_adapters.litellm import LiteLLMAdapter

OUT_DIR = Path(__file__).parent / "out_spool"


def _init_record_mode(out_dir: Path) -> None:
    tracelens.init(project="litellm-demo", mode="record", transport="none")
    cfg = Config(project="litellm-demo", mode="record", transport="none", flush_interval_s=0.05)
    client = Client(cfg, transport=FileTransport(spool_dir=out_dir))
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def main(out_dir: Path | None = None) -> str:
    out_dir = out_dir if out_dir is not None else OUT_DIR

    install_fake_litellm_module()
    adapter = LiteLLMAdapter()

    try:
        _init_record_mode(out_dir)
        adapter.install()

        import litellm

        with tracelens.workflow("litellm-demo", input={"user_msg": "hello via LiteLLM"}) as wf:
            with tracelens.step(
                "litellm-completion",
                input={"prompt": "hello"},
                determinism="deterministic",
                effect="pure",
            ) as step:
                response = litellm.completion(
                    litellm_call_id="litellm-demo-call",
                    model="gpt-4o",
                    messages=[{"role": "user", "content": "hello"}],
                    litellm_params={
                        "custom_llm_provider": "openai",
                        "fallbacks": [{"model": "claude-3-haiku", "provider": "anthropic"}],
                        "retry_index": 1,
                    },
                    max_tokens=64,
                )
                step.set_output({"content": response.choices[0].message.content})

            wf.set_output({"status": "ok"})

        tracelens.flush(timeout_s=5.0)
        return wf.trace_id
    finally:
        adapter.uninstall()
        uninstall_fake_litellm_module()
        tracelens.shutdown()


if __name__ == "__main__":
    trace_id = main()
    print(f"trace_id={trace_id}")
    print(f"output_dir={OUT_DIR}")
