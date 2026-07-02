import { test } from "node:test";
import assert from "node:assert/strict";
import { buildTraceModel, type EventLike } from "../trace-model.ts";
import { cull, hitTest, ROW_HEIGHT, TimeScale } from "../view.ts";

const T0 = Date.parse("2026-07-02T10:00:00.000Z");
const at = (o: number) => new Date(T0 + o).toISOString();
let n = 0;
const ev = (p: Partial<EventLike>): EventLike => ({
  event_id: `e${n++}`, span_id: "s?", actor_id: "main", phase: "POINT",
  wall_time: at(0), body: "log", ...p,
});

function model(rows = 100) {
  const events: EventLike[] = [ev({ span_id: "w", phase: "START", body: "workflow_start", wall_time: at(0) })];
  for (let i = 0; i < rows - 1; i++) {
    events.push(ev({ span_id: `s${i}`, parent_span_id: "w", phase: "START", body: "step_start", wall_time: at(i * 10) }));
    events.push(ev({ parent_span_id: `s${i}`, phase: "POINT", body: "router", wall_time: at(i * 10 + 3) }));
    events.push(ev({ span_id: `s${i}`, parent_span_id: "w", phase: "END", body: "step_end", wall_time: at(i * 10 + 8) }));
  }
  events.push(ev({ span_id: "w", phase: "END", body: "workflow_end", wall_time: at(rows * 10) }));
  return buildTraceModel(events);
}

test("fit covers the whole trace with padding", () => {
  const m = model();
  const sc = TimeScale.fit(m, 1000);
  assert.ok(sc.d0 < m.tMin && sc.d1 > m.tMax);
  assert.equal(Math.round(sc.toPx(sc.d0)), 0);
  assert.equal(Math.round(sc.toPx(sc.d1)), 1000);
});

test("zoomAt holds the anchor time fixed", () => {
  const m = model();
  const sc = TimeScale.fit(m, 1000);
  const anchorPx = 400;
  const anchorT = sc.toTime(anchorPx);
  const zoomed = sc.zoomAt(anchorPx, 2);
  assert.ok(Math.abs(zoomed.toPx(anchorT) - anchorPx) < 0.5);
  assert.ok(zoomed.d1 - zoomed.d0 < (sc.d1 - sc.d0));
});

test("pan shifts the window and round-trips", () => {
  const m = model();
  const sc = TimeScale.fit(m, 1000);
  const panned = sc.pan(100);
  assert.ok(panned.d0 > sc.d0);
  const t = 12345 + T0;
  assert.ok(Math.abs(panned.toTime(panned.toPx(t)) - t) < 1e-6);
});

test("pan cannot lose the trace entirely", () => {
  const m = model();
  let sc = TimeScale.fit(m, 1000);
  for (let i = 0; i < 100; i++) sc = sc.pan(10_000);
  assert.ok(sc.d0 <= m.tMax, "window kept at least the tail of the trace");
});

test("cull returns only visible rows intersecting the time window", () => {
  const m = model(100);
  const sc = TimeScale.fit(m, 1000);
  const vp = { scale: sc, scrollTopPx: 10 * ROW_HEIGHT, heightPx: 5 * ROW_HEIGHT };
  const c = cull(m, vp);
  assert.equal(c.rowStart, 10);
  assert.equal(c.rowEnd, 15);
  assert.equal(c.visible.length, 5); // fit view: everything in-window
});

test("cull drops rows outside the zoomed time window", () => {
  const m = model(100);
  let sc = TimeScale.fit(m, 1000);
  // zoom hard into the far right end
  for (let i = 0; i < 12; i++) sc = sc.zoomAt(1000, 2);
  const vp = { scale: sc, scrollTopPx: 0, heightPx: 100 * ROW_HEIGHT };
  const c = cull(m, vp);
  assert.ok(c.visible.length < m.rows.length / 2, `only ${c.visible.length} rows should remain`);
});

test("hitTest finds the span bar", () => {
  const m = model(10);
  const sc = TimeScale.fit(m, 1000);
  const vp = { scale: sc, scrollTopPx: 0, heightPx: 10 * ROW_HEIGHT };
  const s = m.rows[3];
  const x = sc.toPx((s.t0 + (s.t1! - s.t0) / 2) as number);
  const y = 3 * ROW_HEIGHT + 12;
  const hit = hitTest(m, vp, x, y);
  assert.equal(hit.kind, "span");
  if (hit.kind === "span") assert.equal(hit.span.spanId, s.spanId);
});

test("hitTest prefers a marker within radius", () => {
  const m = model(10);
  const sc = TimeScale.fit(m, 1000);
  const vp = { scale: sc, scrollTopPx: 0, heightPx: 10 * ROW_HEIGHT };
  const s = m.rows[3];
  const marker = s.markers[0];
  const hit = hitTest(m, vp, sc.toPx(marker.t), 3 * ROW_HEIGHT + 5);
  assert.equal(hit.kind, "marker");
  if (hit.kind === "marker") assert.equal(hit.marker.eventId, marker.eventId);
});

test("hitTest outside any row is none", () => {
  const m = model(3);
  const sc = TimeScale.fit(m, 1000);
  const vp = { scale: sc, scrollTopPx: 0, heightPx: 300 };
  assert.equal(hitTest(m, vp, 500, 3 * ROW_HEIGHT + 200).kind, "none");
});

test("zero-width spans get hit slop", () => {
  const events: EventLike[] = [
    ev({ span_id: "w", phase: "START", body: "workflow_start", wall_time: at(0) }),
    ev({ span_id: "z", parent_span_id: "w", phase: "START", body: "step_start", wall_time: at(50) }),
    ev({ span_id: "z", parent_span_id: "w", phase: "END", body: "step_end", wall_time: at(50) }), // 0ms span
    ev({ span_id: "w", phase: "END", body: "workflow_end", wall_time: at(100) }),
  ];
  const m = buildTraceModel(events);
  const sc = TimeScale.fit(m, 1000);
  const vp = { scale: sc, scrollTopPx: 0, heightPx: 100 };
  const hit = hitTest(m, vp, sc.toPx(Date.parse(at(50))) + 1, ROW_HEIGHT + 5);
  assert.equal(hit.kind, "span");
});
