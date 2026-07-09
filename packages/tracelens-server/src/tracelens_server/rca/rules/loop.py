"""R-LOOP: repeated captured payload digests within one trace."""

from __future__ import annotations

from collections.abc import Iterable

from google.protobuf.message import Message
from tracelens_core.generated.tlp.v2 import tlp_pb2

from tracelens_server.rca.context import RcaContext
from tracelens_server.rca.finding import Evidence, Finding, Rule, register


def _value_digests(event: tlp_pb2.Event) -> list[tuple[str, str]]:
    body_case = event.WhichOneof("body")
    if body_case is None:
        return []
    body = getattr(event, body_case)
    found: list[tuple[str, str]] = []

    def walk(value, path: str) -> None:
        if isinstance(value, tlp_pb2.Value) and value.digest:
            found.append((path, value.digest.hex()))
        if not isinstance(value, Message):
            return
        for descriptor, field_value in value.ListFields():
            field_path = f"{path}.{descriptor.name}" if path else descriptor.name
            if isinstance(field_value, Iterable) and not isinstance(field_value, (bytes, str)):
                for index, item in enumerate(field_value):
                    walk(item, f"{field_path}[{index}]")
            else:
                walk(field_value, field_path)

    walk(body, body_case)
    return found


def _evaluate(ctx: RcaContext) -> list[Finding]:
    by_digest: dict[str, list[tuple[tlp_pb2.Event, str]]] = {}
    for event in ctx.events:
        for path, digest in _value_digests(event):
            by_digest.setdefault(digest, []).append((event, path))

    findings: list[Finding] = []
    for digest, items in sorted(by_digest.items()):
        spans = {event.span_id for event, _ in items}
        if len(items) < 3 or len(spans) < 2:
            continue
        first_event, first_path = items[0]
        findings.append(
            Finding(
                rule_id="R-LOOP",
                severity="info",
                question="why_loop",
                title="Payload digest repeated",
                verdict=(
                    "The same captured payload recurred across spans, which can "
                    "indicate a loop or repeated retry."
                ),
                mechanism=(
                    "At least three captured Values share the same canonical "
                    "digest across multiple spans."
                ),
                confidence="possible",
                suggestion="Inspect the linked spans for retry or loop control conditions.",
                evidence=[
                    Evidence(
                        trace_id=ctx.trace_id,
                        span_id=first_event.span_id,
                        fld=first_path,
                        value=f"sha256:{digest[:16]}",
                        comparison=f"{len(items)} occurrences across {len(spans)} spans",
                    )
                ],
            )
        )
        break
    return findings


register(
    Rule(
        rule_id="R-LOOP",
        questions=("why_loop", "why_failed"),
        precondition=lambda ctx: True,
        evaluate=_evaluate,
    )
)
