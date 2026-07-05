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

import type { TlpEvent, TraceSummary } from "./api-types.ts";

/** Wire-shaped input event. Field names are the server's preserved-field-name
 * (snake_case) dialect per [DECISION R2] -- these mirror TlpEvent
 * (api-types.ts), not this module's own internal camelCase `Span`/`Marker`
 * model types below (which are a derived, TS-internal representation the
 * wire dialect decision doesn't apply to). */
export interface EventLike {
  event_id: string;
  span_id: string;
  parent_span_id?: string;
  actor_id: string;
  phase: "POINT" | "START" | "END";
  wall_time: string; // RFC3339 — display/geometry only, never ordering
  body: string; // oneof case name, e.g. "model_request", "tool_end", "router"
  status?: string; // extracted hot column when available
  label?: string; // human-friendly boundary/workflow name for UI rows
}

export type SpanClass =
  | "model" | "tool" | "retrieval" | "router" | "validation" | "memory"
  | "cache" | "state" | "input" | "error" | "step";

// [DECISION R2]: body case name STRING VALUES (what `EventLike.body` holds)
// are the server's snake_case proto oneof case names -- e.g. "model_request",
// not "modelRequest". `EventLike`'s own field names (eventId/spanId/...) stay
// as this module's TS-level convention (see the interface above); only the
// body-case-name strings this map is keyed on must match the wire dialect.
const CLASS_OF_BODY: Record<string, SpanClass> = {
  workflow_start: "step", workflow_end: "step",
  model_request: "model", model_response: "model", model_stream_chunk: "model",
  tool_start: "tool", tool_end: "tool",
  retrieval_start: "retrieval", retrieval_end: "retrieval",
  memory_op: "memory", state_change: "state", cache_op: "cache",
  router: "router", validation: "validation",
  clock_read: "state", random_draw: "state", uuid_gen: "state", env_read: "state",
  input_await: "input", input: "input",
  step_start: "step", step_end: "step",
  error: "error", log: "step", sync: "state",
  checkpoint: "state", register_boundary: "state",
  uninstrumented_io: "error", raw_body: "step",
};
const BODY_CASES = new Set(Object.keys(CLASS_OF_BODY));
const ENVELOPE_KEYS = new Set([
  "event_id", "trace_id", "span_id", "parent_span_id", "actor_id", "project_id",
  "session_id", "wall_time", "lamport", "seq", "phase", "determinism", "effect",
  "capture_mode", "attributes", "sdk", "replay",
]);

export function bodyCaseOf(event: TlpEvent): string {
  for (const key of Object.keys(event)) {
    if (!ENVELOPE_KEYS.has(key) && BODY_CASES.has(key)) return key;
  }
  return "raw_body";
}

function statusOf(body: unknown): string | undefined {
  if (!body || typeof body !== "object") return undefined;
  const maybeResult = (body as { result?: { status?: unknown } }).result;
  return typeof maybeResult?.status === "string" ? maybeResult.status : undefined;
}

function recordOf(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function stripBoundaryClass(boundaryId: string): string {
  const index = boundaryId.indexOf(":");
  return index >= 0 ? boundaryId.slice(index + 1) : boundaryId;
}

function labelOf(bodyCase: string, body: unknown): string | undefined {
  const record = recordOf(body);
  if (!record) return undefined;

  const field =
    bodyCase === "workflow_start" && typeof record.workflow_name === "string"
      ? record.workflow_name
      : bodyCase === "router" && typeof record.router_name === "string"
        ? record.router_name
        : bodyCase === "validation" && typeof record.validator === "string"
          ? record.validator
          : undefined;
  if (field) return field;

  const call = recordOf(record.call);
  const boundaryId = call?.boundary_id;
  return typeof boundaryId === "string" && boundaryId ? stripBoundaryClass(boundaryId) : undefined;
}

export function normalizeTlpEvent(event: TlpEvent): EventLike {
  const body = bodyCaseOf(event);
  const label = labelOf(body, event[body]);
  return {
    event_id: event.event_id,
    span_id: event.span_id,
    parent_span_id: event.parent_span_id,
    actor_id: event.actor_id,
    phase: event.phase,
    wall_time: event.wall_time,
    body,
    status: statusOf(event[body]),
    ...(label ? { label } : {}),
  };
}

export interface LiveFrameLike {
  event?: TlpEvent;
  trace_finalized?: Pick<TraceSummary, "trace_id">;
}

export function firstNavigableTraceId(frame: LiveFrameLike): string | null {
  if (frame.trace_finalized) return frame.trace_finalized.trace_id;
  // Pre-workflow setup events can arrive first; the UI flips only once a real
  // workflow span exists, or when finalization announces an inspectable trace.
  if (frame.event && bodyCaseOf(frame.event) === "workflow_start") return frame.event.trace_id;
  return null;
}

function spanName(e: EventLike): string {
  return e.label ? e.label : e.body;
}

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
    let s = spans.get(e.span_id);
    if (!s) {
      s = {
        spanId: e.span_id,
        parentSpanId: e.parent_span_id ?? null,
        cls: CLASS_OF_BODY[e.body] ?? "step",
        name: spanName(e),
        actorId: e.actor_id,
        depth: 0,
        row: -1,
        t0: ms(e.wall_time),
        t1: null,
        error: false,
        markers: [],
        children: [],
      };
      spans.set(e.span_id, s);
      order.push(s);
    }
    return s;
  };

  for (const e of events) {
    const t = ms(e.wall_time);
    if (t < tMin) tMin = t;
    if (t > tMax) tMax = t;
    laneOf(e.actor_id);

    if (e.phase === "START") {
      const s = ensureSpan(e);
      s.t0 = Math.min(s.t0, t);
      s.name = spanName(e);
      s.cls = CLASS_OF_BODY[e.body] ?? "step";
    } else if (e.phase === "END") {
      const s = ensureSpan(e);
      s.t1 = t;
      if (e.status === "ERROR" || e.status === "TIMEOUT") s.error = true;
    } else {
      // POINT: a marker on its PARENT span's row; errors also flag the parent.
      const parentId = e.parent_span_id;
      const parent = parentId ? spans.get(parentId) : undefined;
      const marker: Marker = {
        eventId: e.event_id,
        t,
        cls: CLASS_OF_BODY[e.body] ?? "state",
        body: e.body,
      };
      if (parent) {
        parent.markers.push(marker);
        if (e.body === "error" || e.body === "uninstrumented_io") parent.error = true;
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
