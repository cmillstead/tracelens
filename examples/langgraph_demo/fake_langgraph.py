"""Bundled fake LangGraph module for the S1.6 adapter golden demo."""

from __future__ import annotations

import sys
import types
from collections.abc import Callable
from typing import Any


class BaseCallbackHandler:
    pass


class StateGraph:
    def __init__(self, _state_schema: object | None = None) -> None:
        self.nodes: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
        self.routers: dict[str, tuple[Callable[[dict[str, Any]], str], dict[str, str]]] = {}
        self.entry_point = ""
        self.finish_point = ""

    def add_node(self, name: str, fn: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        self.nodes[name] = fn

    def set_entry_point(self, name: str) -> None:
        self.entry_point = name

    def set_finish_point(self, name: str) -> None:
        self.finish_point = name

    def add_conditional_edges(
        self,
        source: str,
        path: Callable[[dict[str, Any]], str],
        path_map: dict[str, str],
    ) -> None:
        self.routers[source] = (path, path_map)

    def compile(self):
        return _CompiledGraph(self)


class _CompiledGraph:
    def __init__(self, graph: StateGraph) -> None:
        self.graph = graph

    def invoke(self, state: dict[str, Any]) -> dict[str, Any]:
        import langgraph

        current = self.graph.entry_point
        current_state = dict(state)
        while current:
            current_state = self.graph.nodes[current](current_state)
            for callback in list(langgraph.callbacks):
                callback.on_checkpoint_put(state=current_state, old_state=state)

            if current == self.graph.finish_point:
                break
            if current in self.graph.routers:
                router, path_map = self.graph.routers[current]
                route = router(current_state)
                chosen = path_map[route]
                for callback in list(langgraph.callbacks):
                    callback.on_conditional_edge(
                        state=current_state,
                        chosen=chosen,
                        alternatives=list(path_map.values()),
                        reason=f"route={route}",
                    )
                current = chosen
            else:
                break
        return current_state


def install_fake_langgraph_module() -> None:
    langgraph_mod = types.ModuleType("langgraph")
    langgraph_mod.BaseCallbackHandler = BaseCallbackHandler
    langgraph_mod.callbacks = []
    langgraph_mod.StateGraph = StateGraph
    sys.modules["langgraph"] = langgraph_mod


def uninstall_fake_langgraph_module() -> None:
    sys.modules.pop("langgraph", None)
