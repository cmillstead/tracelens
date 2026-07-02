import { test } from "node:test";
import assert from "node:assert/strict";
import { buildTraceModel, type EventLike } from "../trace-model.ts";

const T0 = "2026-07-02T10:00:00.000Z";
const at = (msOffset: number) => new Date(Date.parse(T0) + msOffset).toISOString();
let n = 0;
const ev = (p: Partial<EventLike>): EventLike => ({
  eventId: `e${n++}`, spanId: "s?", actorId: "main", phase: "POINT",
  wallTime: at(0), body: "log", ...p,
});

function demoTrace(): EventLike[] {
  return [
    ev({ spanId: "w", phase: "START", body: "workflowStart", wallTime: at(0) }),
    ev({ spanId: "a", parentSpanId: "w", phase: "START", body: "modelRequest", wallTime: at(10) }),
    ev({ spanId: "a", parentSpanId: "w", phase: "END", body: "modelResponse", wallTime: at(200) }),
    ev({ spanId: "b", parentSpanId: "w", phase: "START", body: "toolStart", wallTime: at(210) }),
    ev({ parentSpanId: "b", phase: "POINT", body: "cacheOp", wallTime: at(220) }),
    ev({ spanId: "b", parentSpanId: "w", phase: "END", body: "toolEnd", wallTime: at(400), status: "ERROR" }),
    ev({ spanId: "w", phase: "END", body: "workflowEnd", wallTime: at(500) }),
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
  assert.equal(b.markers[0].body, "cacheOp");
});

test("END status ERROR flags the span", () => {
  const m = buildTraceModel(demoTrace());
  assert.equal(m.rows[2].error, true);
  assert.equal(m.rows[1].error, false);
});

test("unterminated spans surface, extended to trace end", () => {
  const events = demoTrace().filter((e) => !(e.spanId === "b" && e.phase === "END"));
  const m = buildTraceModel(events);
  assert.equal(m.unterminated.length, 1);
  assert.equal(m.unterminated[0].spanId, "b");
  assert.equal(m.unterminated[0].t1, null);
});

test("input order is preserved — never re-sorted by wall time", () => {
  // lamport order intentionally disagrees with wall time (clock skew):
  const events: EventLike[] = [
    ev({ spanId: "w", phase: "START", body: "workflowStart", wallTime: at(100) }),
    ev({ spanId: "x", parentSpanId: "w", phase: "START", body: "toolStart", wallTime: at(50) }), // earlier wall time!
    ev({ spanId: "x", parentSpanId: "w", phase: "END", body: "toolEnd", wallTime: at(60) }),
    ev({ spanId: "y", parentSpanId: "w", phase: "START", body: "toolStart", wallTime: at(200) }),
    ev({ spanId: "y", parentSpanId: "w", phase: "END", body: "toolEnd", wallTime: at(210) }),
    ev({ spanId: "w", phase: "END", body: "workflowEnd", wallTime: at(300) }),
  ];
  const m = buildTraceModel(events);
  assert.deepEqual(m.rows.map((s) => s.spanId), ["w", "x", "y"]); // arrival order wins
});

test("orphan POINT is synthesized as a row, not dropped", () => {
  const m = buildTraceModel([ev({ spanId: "solo", phase: "POINT", body: "error", wallTime: at(5) })]);
  assert.equal(m.rows.length, 1);
  assert.equal(m.rows[0].markers.length, 1);
});

test("actor lanes are assigned in first-seen order", () => {
  const events = [
    ev({ spanId: "w", phase: "START", body: "workflowStart", actorId: "main" }),
    ev({ spanId: "p", parentSpanId: "w", phase: "START", body: "stepStart", actorId: "task:planner" }),
  ];
  const m = buildTraceModel(events);
  assert.equal(m.actorLanes.get("main"), 0);
  assert.equal(m.actorLanes.get("task:planner"), 1);
});

test("10k spans build fast enough for first-paint budget", () => {
  const events: EventLike[] = [ev({ spanId: "w", phase: "START", body: "workflowStart", wallTime: at(0) })];
  for (let i = 0; i < 10_000; i++) {
    events.push(ev({ spanId: `s${i}`, parentSpanId: "w", phase: "START", body: "stepStart", wallTime: at(i) }));
    events.push(ev({ spanId: `s${i}`, parentSpanId: "w", phase: "END", body: "stepEnd", wallTime: at(i + 1) }));
  }
  const start = performance.now();
  const m = buildTraceModel(events);
  const took = performance.now() - start;
  assert.equal(m.rows.length, 10_001);
  assert.ok(took < 500, `model build took ${took}ms (budget 500ms incl. slack)`);
});
