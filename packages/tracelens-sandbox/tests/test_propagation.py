"""Dirty-set propagation. Spec: SPEC_5 §16.6 + A-R1.4."""

from hypothesis import given
from hypothesis import strategies as st
from tracelens_sandbox.propagation import EdgeKind, Node, PropagationGraph, ProvEdge


def g(nodes, edges):
    return PropagationGraph([Node(n, i, f"out-{n}".encode()) for i, n in enumerate(nodes)], edges)


def test_exact_reachability_data_edges():
    gr = g(["a", "b", "c", "d"], [ProvEdge("a", "b"), ProvEdge("b", "c")])
    ds = gr.compute({"a"})
    assert ds.mode == "exact" and ds.dirty == {"a", "b", "c"}
    assert not ds.is_dirty(Node("d", 3))


def test_control_edges_propagate():
    gr = g(["router", "branch"], [ProvEdge("router", "branch", EdgeKind.CONTROL)])
    assert gr.compute({"router"}).dirty == {"router", "branch"}


def test_order_edges_do_not_propagate():
    gr = g(["a", "b"], [ProvEdge("a", "b", EdgeKind.ORDER)])
    assert gr.compute({"a"}).dirty == {"a"}


def test_unknown_transform_degrades_to_conservative():
    gr = g(["a", "b", "c"], [ProvEdge("a", "b", transform="unknown")])
    ds = gr.compute({"a"})
    assert ds.mode == "conservative"
    assert ds.conservative_from_lamport == 0
    assert ds.is_dirty(Node("c", 2))  # later-lamport node dirty by fiat


def test_opaque_region_degrades_to_conservative():
    # dirty node has no provenance out, but later nodes exist
    gr = g(["a", "b"], [])
    assert gr.compute({"a"}).mode == "conservative"
    # ...but a terminal node (nothing after it) stays exact
    assert gr.compute({"b"}).mode == "exact"


def test_converge_cleans_descendants():
    gr = g(["a", "b", "c"], [ProvEdge("a", "b"), ProvEdge("b", "c")])
    ds = gr.compute({"a"})
    cleaned = gr.converge(ds, "a", b"out-a")  # reproduced recorded output
    assert cleaned == {"b", "c"} and ds.dirty == {"a"}


def test_converge_noop_on_different_digest():
    gr = g(["a", "b"], [ProvEdge("a", "b")])
    ds = gr.compute({"a"})
    assert gr.converge(ds, "a", b"CHANGED") == set()
    assert ds.dirty == {"a", "b"}


def test_converge_keeps_multi_path_dirty():
    # b depends on BOTH a (converged) and x (still overridden)
    gr = g(["a", "x", "b"], [ProvEdge("a", "b"), ProvEdge("x", "b")])
    ds = gr.compute({"a", "x"})
    cleaned = gr.converge(ds, "a", b"out-a")
    assert "b" not in cleaned and "b" in ds.dirty


def test_converge_never_acts_in_conservative_mode():
    gr = g(["a", "b"], [ProvEdge("a", "b", transform="unknown")])
    ds = gr.compute({"a"})
    assert gr.converge(ds, "a", b"out-a") == set()


@given(st.integers(2, 12), st.data())
def test_exact_dirty_set_equals_reachability(n, data):
    nodes = [f"n{i}" for i in range(n)]
    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            if data.draw(st.booleans()):
                edges.append(ProvEdge(nodes[i], nodes[j]))
    roots = {nodes[data.draw(st.integers(0, n - 1))]}
    gr = g(nodes, edges)
    ds = gr.compute(roots)
    # independent reachability computation
    adj = {}
    for e in edges:
        adj.setdefault(e.source, set()).add(e.dependent)
    reach, frontier = set(roots), list(roots)
    while frontier:
        for d in adj.get(frontier.pop(), ()):
            if d not in reach:
                reach.add(d)
                frontier.append(d)
    assert ds.dirty == reach  # holds in both modes: conservative widens via
    # lamport check, but .dirty itself stays exact
