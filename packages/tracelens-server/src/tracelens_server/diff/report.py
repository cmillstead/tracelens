"""DiffReport contract. Spec: SPEC_5 §17 (shape is normative — the UI's DiffViewer
and the CI action both consume exactly this)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ChangeType = Literal["text_diff", "doc_set_diff", "json_diff", "numeric", "value"]


@dataclass
class FieldChange:
    fld: str  # e.g. "model_request.messages"
    type: ChangeType
    a: Any = None
    b: Any = None
    diff: str | None = None  # unified diff (text_diff)
    added_docs: list[str] = field(default_factory=list)
    removed_docs: list[str] = field(default_factory=list)
    score_changes: list[dict] = field(default_factory=list)


@dataclass
class SpanDiff:
    kind: Literal["matched", "added", "removed"]
    a_span_id: str | None
    b_span_id: str | None
    changes: list[FieldChange] = field(default_factory=list)


@dataclass
class DiffReport:
    summary: dict  # cost/duration/tokens/status/models_changed/score/span counts
    spans: list[SpanDiff]
    divergences: list[Any] = field(default_factory=list)  # sandbox Divergence objects

    # Alignment contract (SPEC_5 §17.1): replay pairs align EXACTLY by
    # replay.source_span; arbitrary pairs by tree-LCS over (boundary_id|body_type,
    # name) with payload-summary Levenshtein tiebreak. Implement in S2.4.
