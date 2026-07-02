/**
 * Trace model — the Timeline's immutable data structure.
 * Contract: ui/src/components/Timeline.contract.md (normative); SPEC_6 §21.4.
 *
 * Input events arrive in authoritative order (lamport, actor, seq) from the
 * API. This module NEVER re-sorts by wall time (CLAUDE.md rule 3); row order
 * is DFS over the span tree using first-seen (i.e. lamport) order of children.
 *
 * Dependency-free and DOM-free: testable under `node --test`.
 */

export interface EventLike {
  eventId: string;
  spanId: string;
  parentSpanId?: string;
  actorId: string;
  phase: "POINT" | "START" | "END";
  wallTime: string; // RFC3339 — display/geometry only, never ordering
  body: string; // oneof case name, e.g. "modelRequest", "toolEnd", "router"
  status?: string; // extracted hot column when available
}

export type SpanClass =
  | "model" | "tool" | "retrieval" | "router" | "validation" | "memory"
  | "cache" | "state" | "input" | "error" | "step";

const CLASS_OF_BODY: Record<string, SpanClass> = {
  workflowStart: "step", workflowEnd: "step",
  modelRequest: "model", modelResponse: "model", modelStreamChunk: "model",
  toolStart: "tool", toolEnd: "tool",
  retrievalStart: "retrieval", retrievalEnd: "retrieval",
  memoryOp: "memory", stateChange: "state", cacheOp: "cache",
  router: "router", validation: "validation",
  clockRead: "state", randomDraw: "state", uuidGen: "state", envRead: "state",
  inputAwait: "input", input: "input",
  stepStart: "step", stepEnd: "step",
  error: "error", log: "step", sync: "state",
  checkpoint: "state", registerBoundary: "state",
  uninstrumentedIo: "error", rawBody: "step",
};

export interface Marker {
  eventId: string;
  t: number; // ms epoch
  cls: SpanClass;
  body: string;
}

export interface Span {
  spanId: string;
  parentSpanId: string | null;
  cls: SpanClass;
  name: string; // body case of the START (or POINT) event
  actorId: string;
  depth: number;
  row: number; // DFS order — assigned by buildTraceModel
  t0: number;
  t1: number | null; // null = unterminated (feeds R-UNTERMINATED visibility)
  error: boolean;
  markers: Marker[];
  children: Span[];
}

export interface TraceModel {
  roots: Span[];
  rows: Span[]; // index = row number
  tMin: number;
  tMax: number; // max observed time (unterminated spans extend to this)
  actorLanes: Map<string, number>; // actorId -> lane index for tinting
  unterminated: Span[];
}

const ms = (rfc3339: string): number => Date.parse(rfc3339);

/** Build the immutable model. O(n) over events; call once per trace load. */
export function buildTraceModel(events: EventLike[]): TraceModel {
  const spans = new Map<string, Span>();
  const order: Span[] = []; // first-seen (lamport) order
  let tMin = Infinity;
  let tMax = -Infinity;
  const actorLanes = new Map<string, number>();

  const laneOf = (actor: string): void => {
    if (!actorLanes.has(actor)) actorLanes.set(actor, actorLanes.size);
  };

  const ensureSpan = (e: EventLike): Span => {
    let s = spans.get(e.spanId);
    if (!s) {
      s = {
        spanId: e.spanId,
        parentSpanId: e.parentSpanId ?? null,
        cls: CLASS_OF_BODY[e.body] ?? "step",
        name: e.body,
        actorId: e.actorId,
        depth: 0,
        row: -1,
        t0: ms(e.wallTime),
        t1: null,
        error: false,
        markers: [],
        children: [],
      };
      spans.set(e.spanId, s);
      order.push(s);
    }
    return s;
  };

  for (const e of events) {
    const t = ms(e.wallTime);
    if (t < tMin) tMin = t;
    if (t > tMax) tMax = t;
    laneOf(e.actorId);

    if (e.phase === "START") {
      const s = ensureSpan(e);
      s.t0 = Math.min(s.t0, t);
      s.name = e.body;
      s.cls = CLASS_OF_BODY[e.body] ?? "step";
    } else if (e.phase === "END") {
      const s = ensureSpan(e);
      s.t1 = t;
      if (e.status === "ERROR" || e.status === "TIMEOUT") s.error = true;
    } else {
      // POINT: a marker on its PARENT span's row; errors also flag the parent.
      const parentId = e.parentSpanId;
      const parent = parentId ? spans.get(parentId) : undefined;
      const marker: Marker = {
        eventId: e.eventId,
        t,
        cls: CLASS_OF_BODY[e.body] ?? "state",
        body: e.body,
      };
      if (parent) {
        parent.markers.push(marker);
        if (e.body === "error" || e.body === "uninstrumentedIo") parent.error = true;
      } else {
        // POINT with no parent (or parent unseen): synthesize a zero-length
        // row so nothing is silently dropped (rule 6 spirit).
        const s = ensureSpan(e);
        s.t1 = t;
        s.markers.push(marker);
      }
    }
  }

  // tree links in first-seen order (stable — children appear after parents in
  // lamport order for well-formed traces; orphans become roots, visibly).
  const roots: Span[] = [];
  for (const s of order) {
    const parent = s.parentSpanId ? spans.get(s.parentSpanId) : undefined;
    if (parent && parent !== s) {
      parent.children.push(s);
      s.depth = parent.depth + 1;
    } else {
      roots.push(s);
    }
  }
  // depth must be recomputed top-down (a child may be first-seen before its
  // parent got its own depth via a grandparent).
  const rows: Span[] = [];
  const assign = (s: Span, depth: number): void => {
    s.depth = depth;
    s.row = rows.length;
    rows.push(s);
    for (const c of s.children) assign(c, depth + 1);
  };
  for (const r of roots) assign(r, 0);

  if (!Number.isFinite(tMin)) tMin = 0;
  if (!Number.isFinite(tMax)) tMax = tMin;

  return {
    roots,
    rows,
    tMin,
    tMax,
    actorLanes,
    unterminated: rows.filter((s) => s.t1 === null),
  };
}
