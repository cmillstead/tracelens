/**
 * Viewport math for the Timeline canvas: time<->pixel transform with anchored
 * zoom, row geometry, culling, and hit-testing. Pure and DOM-free (the canvas
 * component owns the actual 2D context; this owns every coordinate decision so
 * it can be tested headlessly). Contract: Timeline.contract.md.
 */

import type { Marker, Span, TraceModel } from "./trace-model.ts";

export const ROW_HEIGHT = 24;
export const MARKER_HIT_RADIUS_PX = 6;
const MIN_SPAN_PX = 40; // minimum zoom: whole trace can't shrink below viewport
const MAX_PX_PER_MS = 1000; // maximum zoom: 1px = 1µs

export class TimeScale {
  /** Visible time window [d0, d1] mapped onto [0, widthPx]. */
  d0: number;
  d1: number;
  widthPx: number;
  private readonly tMin: number;
  private readonly tMax: number;

  // NOTE: no TS "parameter properties" anywhere in ui/src/lib — these files run
  // under `node --experimental-strip-types --test` (strip-only mode) in CI.
  constructor(d0: number, d1: number, widthPx: number, tMin: number, tMax: number) {
    this.d0 = d0;
    this.d1 = d1;
    this.widthPx = widthPx;
    this.tMin = tMin;
    this.tMax = tMax;
  }

  static fit(model: TraceModel, widthPx: number): TimeScale {
    const pad = Math.max(1, (model.tMax - model.tMin) * 0.02);
    return new TimeScale(model.tMin - pad, model.tMax + pad, widthPx, model.tMin, model.tMax);
  }

  toPx(t: number): number {
    return ((t - this.d0) / (this.d1 - this.d0)) * this.widthPx;
  }

  toTime(px: number): number {
    return this.d0 + (px / this.widthPx) * (this.d1 - this.d0);
  }

  /** Zoom by factor with the time under `anchorPx` held fixed (wheel UX). */
  zoomAt(anchorPx: number, factor: number): TimeScale {
    const anchorT = this.toTime(anchorPx);
    let span = (this.d1 - this.d0) / factor;
    const full = Math.max(1, this.tMax - this.tMin) * 1.04;
    span = Math.min(span, Math.max(full, this.widthPx / MAX_PX_PER_MS));
    span = Math.max(span, this.widthPx / MAX_PX_PER_MS, MIN_SPAN_PX / MAX_PX_PER_MS);
    const frac = anchorPx / this.widthPx;
    let d0 = anchorT - span * frac;
    let d1 = d0 + span;
    [d0, d1] = clampWindow(d0, d1, this.tMin, this.tMax);
    return new TimeScale(d0, d1, this.widthPx, this.tMin, this.tMax);
  }

  pan(deltaPx: number): TimeScale {
    const dt = (deltaPx / this.widthPx) * (this.d1 - this.d0);
    const [d0, d1] = clampWindow(this.d0 + dt, this.d1 + dt, this.tMin, this.tMax);
    return new TimeScale(d0, d1, this.widthPx, this.tMin, this.tMax);
  }
}

function clampWindow(d0: number, d1: number, tMin: number, tMax: number): [number, number] {
  // keep at least some trace in view; allow 50% overscroll of the window size
  const span = d1 - d0;
  const slack = span * 0.5;
  if (d1 < tMin + slack * 0) d0 = tMin - span + 1; // degenerate guard
  if (d0 > tMax) {
    d0 = tMax - span * 0.5;
    d1 = d0 + span;
  }
  if (d1 < tMin) {
    d1 = tMin + span * 0.5;
    d0 = d1 - span;
  }
  return [d0, d1];
}

export interface Viewport {
  scale: TimeScale;
  scrollTopPx: number;
  heightPx: number;
}

export interface CullResult {
  rowStart: number; // inclusive
  rowEnd: number; // exclusive
  visible: Span[]; // rows in [rowStart, rowEnd) whose bar/markers intersect time window
}

/** Rows are fixed-height; culling is O(visible rows). */
export function cull(model: TraceModel, vp: Viewport): CullResult {
  const rowStart = Math.max(0, Math.floor(vp.scrollTopPx / ROW_HEIGHT));
  const rowEnd = Math.min(model.rows.length, Math.ceil((vp.scrollTopPx + vp.heightPx) / ROW_HEIGHT));
  const { d0, d1 } = vp.scale;
  const visible: Span[] = [];
  for (let r = rowStart; r < rowEnd; r++) {
    const s = model.rows[r];
    const end = s.t1 ?? model.tMax; // unterminated: extend to trace end (contract)
    const barIntersects = s.t0 <= d1 && end >= d0;
    const markerIntersects = !barIntersects && s.markers.some((m) => m.t >= d0 && m.t <= d1);
    if (barIntersects || markerIntersects) visible.push(s);
  }
  return { rowStart, rowEnd, visible };
}

export type Hit =
  | { kind: "span"; span: Span }
  | { kind: "marker"; span: Span; marker: Marker }
  | { kind: "none" };

/**
 * Hit-test at canvas coordinates. Markers win over the bar when within
 * MARKER_HIT_RADIUS_PX (they're small and drawn on top). Marker search is a
 * binary search over the row's time-sorted markers — no O(n) scans in
 * mousemove (contract requirement).
 */
export function hitTest(model: TraceModel, vp: Viewport, xPx: number, yPx: number): Hit {
  const row = Math.floor((vp.scrollTopPx + yPx) / ROW_HEIGHT);
  if (row < 0 || row >= model.rows.length) return { kind: "none" };
  const s = model.rows[row];
  const t = vp.scale.toTime(xPx);

  const m = nearestMarker(s.markers, t);
  if (m && Math.abs(vp.scale.toPx(m.t) - xPx) <= MARKER_HIT_RADIUS_PX) {
    return { kind: "marker", span: s, marker: m };
  }

  const end = s.t1 ?? model.tMax;
  // give zero/near-zero-width bars a minimum 2px hit slop
  const x0 = vp.scale.toPx(s.t0);
  const x1 = Math.max(vp.scale.toPx(end), x0 + 2);
  if (xPx >= x0 && xPx <= x1) return { kind: "span", span: s };
  return { kind: "none" };
}

/** Binary search: markers are appended in lamport order, which is time-ordered
 * per actor but not globally — buildTraceModel appends per-parent, so sort
 * lazily once (cached via a WeakMap) and search. */
const sortedCache = new WeakMap<Marker[], Marker[]>();

function nearestMarker(markers: Marker[], t: number): Marker | null {
  if (markers.length === 0) return null;
  let sorted = sortedCache.get(markers);
  if (!sorted) {
    sorted = [...markers].sort((a, b) => a.t - b.t);
    sortedCache.set(markers, sorted);
  }
  let lo = 0;
  let hi = sorted.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (sorted[mid].t < t) lo = mid + 1;
    else hi = mid;
  }
  const cand = sorted[lo];
  const prev = lo > 0 ? sorted[lo - 1] : null;
  if (prev && Math.abs(prev.t - t) < Math.abs(cand.t - t)) return prev;
  return cand;
}
