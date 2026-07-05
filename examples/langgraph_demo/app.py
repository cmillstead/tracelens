"""S1.6 LangGraph adapter demo against a bundled fake LangGraph module.

This is both a runnable example and the source of
`examples/golden/langgraph.jsonl`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import tracelens
from fake_langgraph import install_fake_langgraph_module, uninstall_fake_langgraph_module
from tracelens.client import Client
from tracelens.config import Config
from tracelens.transports.file import FileTransport
from tracelens_adapters.langgraph import LangGraphAdapter, wrap_node

OUT_DIR = Path(__file__).parent / "out_spool"


def _init_record_mode(out_dir: Path) -> None:
    tracelens.init(project="langgraph-demo", mode="record", transport="none")
    cfg = Config(project="langgraph-demo", mode="record", transport="none", flush_interval_s=0.05)
    client = Client(cfg, transport=FileTransport(spool_dir=out_dir))
    with tracelens._STATE_LOCK:
        old_client = tracelens._client
        tracelens._client = client
        tracelens._config = cfg
    if old_client is not None:
        old_client.shutdown()


def _build_graph():
    import langgraph

    graph = langgraph.StateGraph(dict)

    def classify(state: dict[str, Any]) -> dict[str, Any]:
        route = "respond" if "hello" in state["message"].lower() else "escalate"
        return {**state, "route": route}

    def respond(state: dict[str, Any]) -> dict[str, Any]:
        return {**state, "answer": f"ack: {state['message']}"}

    graph.add_node("classify", wrap_node("classify", classify))
    graph.add_node("respond", wrap_node("respond", respond))
    graph.set_entry_point("classify")
    graph.set_finish_point("respond")
    graph.add_conditional_edges("classify", lambda state: state["route"], {"respond": "respond"})
    return graph.compile()


def main(out_dir: Path | None = None) -> str:
    out_dir = out_dir if out_dir is not None else OUT_DIR

    install_fake_langgraph_module()
    adapter = LangGraphAdapter()

    try:
        _init_record_mode(out_dir)
        adapter.install()

        graph = _build_graph()

        with tracelens.workflow("langgraph-demo", input={"message": "hello graph"}) as wf:
            result = graph.invoke({"message": "hello graph"})
            wf.set_output(result)

        tracelens.flush(timeout_s=5.0)
        return wf.trace_id
    finally:
        adapter.uninstall()
        uninstall_fake_langgraph_module()
        tracelens.shutdown()


if __name__ == "__main__":
    trace_id = main()
    print(f"trace_id={trace_id}")
    print(f"output_dir={OUT_DIR}")
