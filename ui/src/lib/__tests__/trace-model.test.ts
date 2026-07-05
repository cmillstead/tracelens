import { test } from "node:test";
import assert from "node:assert/strict";
import {
  buildTraceModel,
  firstNavigableTraceId,
  normalizeTlpEvent,
  type EventLike,
} from "../trace-model.ts";
import type { TlpEvent } from "../api-types.ts";

const T0 = "2026-07-02T10:00:00.000Z";
const at = (msOffset: number) => new Date(Date.parse(T0) + msOffset).toISOString();
let n = 0;
const ev = (p: Partial<EventLike>): EventLike => ({
  event_id: `e${n++}`, span_id: "s?", actor_id: "main", phase: "POINT",
  wall_time: at(0), body: "log", ...p,
});

function demoTrace(): EventLike[] {
  return [
    ev({ span_id: "w", phase: "START", body: "workflow_start", wall_time: at(0) }),
    ev({ span_id: "a", parent_span_id: "w", phase: "START", body: "model_request", wall_time: at(10) }),
    ev({ span_id: "a", parent_span_id: "w", phase: "END", body: "model_response", wall_time: at(200) }),
    ev({ span_id: "b", parent_span_id: "w", phase: "START", body: "tool_start", wall_time: at(210) }),
    ev({ parent_span_id: "b", phase: "POINT", body: "cache_op", wall_time: at(220) }),
    ev({ span_id: "b", parent_span_id: "w", phase: "END", body: "tool_end", wall_time: at(400), status: "ERROR" }),
    ev({ span_id: "w", phase: "END", body: "workflow_end", wall_time: at(500) }),
  ];
}

test("pairs START/END and builds DFS rows", () => {
  const m = buildTraceModel(demoTrace());
  assert.equal(m.rows.length, 3);
  assert.deepEqual(m.rows.map((s) => s.spanId), ["w", "a", "b"]);
  assert.deepEqual(m.rows.map((s) => s.depth), [0, 1, 1]);
  assert.equal(m.rows[1].t1! - m.rows[1].t0, 190);
});

test("POINT events become markers on the parent row", () => {
  const m = buildTraceModel(demoTrace());
  const b = m.rows[2];
  assert.equal(b.markers.length, 1);
  assert.equal(b.markers[0].body, "cache_op");
});

test("END status ERROR flags the span", () => {
  const m = buildTraceModel(demoTrace());
  assert.equal(m.rows[2].error, true);
  assert.equal(m.rows[1].error, false);
});

test("unterminated spans surface, extended to trace end", () => {
  const events = demoTrace().filter((e) => !(e.span_id === "b" && e.phase === "END"));
  const m = buildTraceModel(events);
  assert.equal(m.unterminated.length, 1);
  assert.equal(m.unterminated[0].spanId, "b");
  assert.equal(m.unterminated[0].t1, null);
});

test("input order is preserved — never re-sorted by wall time", () => {
  // lamport order intentionally disagrees with wall time (clock skew):
  const events: EventLike[] = [
    ev({ span_id: "w", phase: "START", body: "workflow_start", wall_time: at(100) }),
    ev({ span_id: "x", parent_span_id: "w", phase: "START", body: "tool_start", wall_time: at(50) }), // earlier wall time!
    ev({ span_id: "x", parent_span_id: "w", phase: "END", body: "tool_end", wall_time: at(60) }),
    ev({ span_id: "y", parent_span_id: "w", phase: "START", body: "tool_start", wall_time: at(200) }),
    ev({ span_id: "y", parent_span_id: "w", phase: "END", body: "tool_end", wall_time: at(210) }),
    ev({ span_id: "w", phase: "END", body: "workflow_end", wall_time: at(300) }),
  ];
  const m = buildTraceModel(events);
  assert.deepEqual(m.rows.map((s) => s.spanId), ["w", "x", "y"]); // arrival order wins
});

test("orphan POINT is synthesized as a row, not dropped", () => {
  const m = buildTraceModel([ev({ span_id: "solo", phase: "POINT", body: "error", wall_time: at(5) })]);
  assert.equal(m.rows.length, 1);
  assert.equal(m.rows[0].markers.length, 1);
});

test("actor lanes are assigned in first-seen order", () => {
  const events = [
    ev({ span_id: "w", phase: "START", body: "workflow_start", actor_id: "main" }),
    ev({ span_id: "p", parent_span_id: "w", phase: "START", body: "step_start", actor_id: "task:planner" }),
  ];
  const m = buildTraceModel(events);
  assert.equal(m.actorLanes.get("main"), 0);
  assert.equal(m.actorLanes.get("task:planner"), 1);
});

test("normalizes preserved-name proto JSON event into timeline input", () => {
  const raw: TlpEvent = {
    event_id: "evt-1",
    trace_id: "trc-1",
    span_id: "span-1",
    parent_span_id: "root",
    actor_id: "main",
    project_id: "proj",
    wall_time: at(42),
    lamport: "2",
    seq: "1",
    phase: "END",
    determinism: "NONDETERMINISTIC",
    effect: "EXTERNAL",
    capture_mode: "RECORD",
    tool_end: { result: { status: "ERROR" } },
  };

  assert.deepEqual(normalizeTlpEvent(raw), {
    event_id: "evt-1",
    span_id: "span-1",
    parent_span_id: "root",
    actor_id: "main",
    phase: "END",
    wall_time: at(42),
    body: "tool_end",
    status: "ERROR",
  });
});

test("normalizes boundary labels for user-facing span rows", () => {
  const raw: TlpEvent = {
    event_id: "evt-2",
    trace_id: "trc-1",
    span_id: "span-2",
    parent_span_id: "root",
    actor_id: "main",
    project_id: "proj",
    wall_time: at(43),
    lamport: "3",
    seq: "2",
    phase: "START",
    determinism: "NONDETERMINISTIC",
    effect: "EXTERNAL",
    capture_mode: "RECORD",
    step_start: { call: { boundary_id: "step:model-ish-call" } },
  };

  const event = normalizeTlpEvent(raw);
  assert.equal(event.label, "model-ish-call");
  const model = buildTraceModel([event]);
  assert.equal(model.rows[0].name, "model-ish-call");
});

test("live navigation waits for workflow start or finalization", () => {
  const workflowStart: TlpEvent = {
    event_id: "evt-3",
    trace_id: "trc-workflow",
    span_id: "span-3",
    actor_id: "main",
    project_id: "proj",
    wall_time: at(44),
    lamport: "4",
    seq: "3",
    phase: "START",
    determinism: "DETERMINISTIC",
    effect: "INTERNAL",
    capture_mode: "RECORD",
    workflow_start: { workflow_name: "record-demo" },
  };
  const setupEvent: TlpEvent = {
    event_id: "evt-4",
    trace_id: "trc-setup",
    span_id: "span-4",
    actor_id: "main",
    project_id: "proj",
    wall_time: at(45),
    lamport: "5",
    seq: "4",
    phase: "POINT",
    determinism: "DETERMINISTIC",
    effect: "INTERNAL",
    capture_mode: "RECORD",
    register_boundary: { boundary_id: "step:model-ish-call" },
  };

  assert.equal(firstNavigableTraceId({ event: setupEvent }), null);
  assert.equal(firstNavigableTraceId({ event: workflowStart }), "trc-workflow");
  assert.equal(
    firstNavigableTraceId({ trace_finalized: { trace_id: "trc-final" } }),
    "trc-final",
  );
});

test("10k spans build fast enough for first-paint budget", () => {
  const events: EventLike[] = [ev({ span_id: "w", phase: "START", body: "workflow_start", wall_time: at(0) })];
  for (let i = 0; i < 10_000; i++) {
    events.push(ev({ span_id: `s${i}`, parent_span_id: "w", phase: "START", body: "step_start", wall_time: at(i) }));
    events.push(ev({ span_id: `s${i}`, parent_span_id: "w", phase: "END", body: "step_end", wall_time: at(i + 1) }));
  }
  const start = performance.now();
  const m = buildTraceModel(events);
  const took = performance.now() - start;
  assert.equal(m.rows.length, 10_001);
  assert.ok(took < 500, `model build took ${took}ms (budget 500ms incl. slack)`);
});
