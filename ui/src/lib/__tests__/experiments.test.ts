import { test } from "node:test";
import assert from "node:assert/strict";

import type { DiffReport, ReplaySession, TraceSummary } from "../api-types.ts";
import {
  buildExperimentTree,
  experimentsAnswer,
  flattenExperimentTree,
  formatDelta,
  overrideSummary,
  replayGateState,
  ultimateAncestor,
} from "../experiments.ts";
import { parseRouteUrl, routeHref } from "../routing.ts";

function trace(id: string, replayOf: string | null, score: number | null, band: TraceSummary["band"]): TraceSummary {
  return {
    trace_id: id,
    workflow_name: `wf-${id}`,
    status: "SUCCESS",
    started_at: `2026-07-02T10:00:0${id.length}.000Z`,
    finished_at: null,
    duration_ms: 10,
    cost_usd: 0,
    tokens_in: 0,
    tokens_out: 0,
    model_set: [],
    error_count: 0,
    event_count: 1,
    tags: [],
    env: "test",
    session_id: null,
    replay_of: replayOf,
    capture_mode: "RECORD",
    score,
    band,
  };
}

test("replayGateState mirrors server authority without hiding submit", () => {
  assert.deepEqual(replayGateState(null), {
    tone: "pending",
    label: "score pending",
    detail: "server will decide",
  });
  assert.equal(replayGateState(trace("a", null, 75, "partial")).tone, "warning");
  assert.equal(
    replayGateState(trace("a", null, 75, "partial")).detail,
    "state-sensitive edits may diverge",
  );
  assert.equal(replayGateState(trace("a", null, 95, "sound")).tone, "ready");
  assert.equal(replayGateState({ ...trace("a", null, 0, "observe"), capture_mode: "OBSERVE" }).tone, "blocked");
  assert.equal(replayGateState({ ...trace("a", null, null, null), capture_mode: "OBSERVE" }).label, "observe capture");
});

test("experiment tree roots replay chains at ultimate ancestor", () => {
  const traces = [
    trace("root", null, 95, "sound"),
    trace("child", "root", 90, "sound"),
    trace("grandchild", "child", 90, "sound"),
    trace("other", null, 90, "sound"),
  ];
  const sessions: ReplaySession[] = [
    {
      id: "r1",
      original_trace: "child",
      overrides: JSON.stringify({ model_calls: { "*": { model: "fake-new" } } }),
      mode: "trace",
      status: "complete",
      result_trace: "grandchild",
      cost_usd: 0.001,
      started_by: null,
      created_at: "2026-07-02T10:00:00.000Z",
    },
  ];

  assert.equal(ultimateAncestor("grandchild", traces), "root");
  const tree = buildExperimentTree(traces, sessions, "grandchild");
  const flat = flattenExperimentTree(tree);

  assert.deepEqual(flat.map((node) => [node.trace.trace_id, node.depth]), [
    ["root", 0],
    ["child", 1],
    ["grandchild", 2],
  ]);
  assert.equal(flat[1].sessions[0].id, "r1");
});

test("experiments route preserves Timeline span param", () => {
  const parsed = parseRouteUrl("http://localhost/p/proj-1/experiments/trc-1?span=span-a");
  assert.deepEqual(parsed, {
    project: "proj-1",
    traceId: "trc-1",
    lens: "experiments",
    spanId: "span-a",
    searchQuery: null,
  });
  assert.equal(routeHref(parsed), "/p/proj-1/experiments/trc-1?span=span-a");
  assert.equal(
    routeHref({ ...parsed, lens: "traces" }),
    "/p/proj-1/traces/trc-1?span=span-a",
  );
});

test("experiments route preserves search query param", () => {
  const parsed = parseRouteUrl("http://localhost/p/proj-1/experiments/trc-1?span=span-a&q=status%20%3D%20failure");
  assert.equal(parsed.searchQuery, "status = failure");
  assert.equal(
    routeHref({ ...parsed, lens: "traces" }),
    "/p/proj-1/traces/trc-1?span=span-a&q=status+%3D+failure",
  );
});

test("diff helpers format deltas for summary cards", () => {
  const report: DiffReport = {
    summary: {
      trace_a: "a",
      trace_b: "b",
      cost_usd: { a: 1, b: 1.25, delta: 0.25 },
      duration_ms: { a: 10, b: 8, delta: -2 },
      tokens: { in: { a: 1, b: 2, delta: 1 }, out: { a: 2, b: 2, delta: 0 } },
      status: { a: "SUCCESS", b: "SUCCESS" },
      score: { a: 100, b: 90, delta: -10 },
      models_changed: [],
      spans: { matched: 2, added: 1, removed: 0, changed: 1 },
    },
    spans: [
      { kind: "matched", a_span_id: "s1", b_span_id: "s1", a_event_ids: [], b_event_ids: [], changes: [] },
      {
        kind: "matched",
        a_span_id: "s2",
        b_span_id: "s2",
        a_event_ids: [],
        b_event_ids: [],
        changes: [{ field: "model", type: "value", a: "old", b: "new" }],
      },
      { kind: "added", a_span_id: null, b_span_id: "s3", a_event_ids: [], b_event_ids: [], changes: [] },
    ],
    divergences: [],
    meta: { alignment_mode: "lcs", caps: {}, truncation: {}, full_payloads: "refs" },
  };

  assert.equal(formatDelta(2, "ms"), "+2ms");
  assert.equal(formatDelta(-0.125), "-0.1250");
  assert.equal(formatDelta(null), "--");
  assert.equal(
    experimentsAnswer(trace("a", null, 95, "sound"), report, replayGateState(trace("a", null, 95, "sound"))),
    "This experiment affected 2 spans and raised cost $0.25.",
  );
  assert.equal(
    experimentsAnswer(
      trace("a", null, 95, "sound"),
      { ...report, summary: { ...report.summary, cost_usd: { a: 1, b: 1.004, delta: 0.004 } } },
      replayGateState(trace("a", null, 95, "sound")),
    ),
    "This experiment affected 2 spans and raised cost $0.0040.",
  );
  assert.equal(
    experimentsAnswer(
      trace("a", null, 95, "sound"),
      { ...report, summary: { ...report.summary, cost_usd: { a: 1, b: 1, delta: 0 } } },
      replayGateState(trace("a", null, 95, "sound")),
    ),
    "This experiment affected 2 spans and left cost unchanged.",
  );
  assert.equal(
    experimentsAnswer(null, null, replayGateState(null)),
    "Select a trace to draft a replay experiment.",
  );
  assert.equal(
    experimentsAnswer(trace("a", null, 95, "sound"), null, replayGateState(trace("a", null, 95, "sound"))),
    "This trace is ready for replay experiments with server-enforced gates.",
  );
  assert.equal(
    experimentsAnswer(trace("a", null, 75, "partial"), null, replayGateState(trace("a", null, 75, "partial"))),
    "Model experiments are available, but state-sensitive edits may diverge.",
  );
  assert.equal(
    experimentsAnswer(trace("a", null, null, null), null, replayGateState(trace("a", null, null, null))),
    "Score is pending, so the server will decide which experiment modes are allowed.",
  );
  assert.equal(
    experimentsAnswer(trace("a", null, 0, "observe"), null, replayGateState(trace("a", null, 0, "observe"))),
    "This trace cannot run overrides; the server will reject unsafe replay modes.",
  );
});

test("overrideSummary names model overrides but degrades safely", () => {
  assert.equal(overrideSummary(JSON.stringify({ model_calls: { "*": { model: "fake-new" } } })), "model -> fake-new");
  assert.equal(overrideSummary("{}"), "ledger replay");
  assert.equal(overrideSummary("{not-json"), "custom replay");
});
