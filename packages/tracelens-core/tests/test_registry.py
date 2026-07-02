"""Boundary registry rules. Spec: SPEC_2 §7.2; SPEC_8 R7 (reserved classes)."""

import pytest
from tracelens_core.registry import BoundaryDecl, BoundaryRegistry


def test_valid_boundary_ids():
    for bid in (
        "model:anthropic.messages",
        "tool:mcp.github.create_issue",
        "retrieval:pgvector.docs-v3",
        "clock:system",
    ):
        BoundaryDecl(bid, "NONDETERMINISTIC", "EXTERNAL")


def test_reserved_classes_rejected():
    with pytest.raises(ValueError, match="reserved"):
        BoundaryDecl("stream:realtime.voice", "NONDETERMINISTIC", "EXTERNAL")
    with pytest.raises(ValueError, match="reserved"):
        BoundaryDecl("actuate:computer.click", "NONDETERMINISTIC", "EXTERNAL")


def test_unknown_class_names_schema_council():
    with pytest.raises(ValueError, match="schema-council"):
        BoundaryDecl("teleport:somewhere.fun", "DETERMINISTIC", "PURE")


def test_registry_returns_sorted_full_table():
    r = BoundaryRegistry()
    r.register(BoundaryDecl("tool:b", "NONDETERMINISTIC", "EXTERNAL"))
    r.register(BoundaryDecl("model:a", "NONDETERMINISTIC", "EXTERNAL"))
    assert [d.boundary_id for d in r.all()] == ["model:a", "tool:b"]
