import { test } from "node:test";
import assert from "node:assert/strict";
import type { TraceSummary } from "../api-types.ts";
import { filterTraceSummaries, summarizeTraceSummaries } from "../trace-list.ts";

const trace = (overrides: Partial<TraceSummary>): TraceSummary => ({
  trace_id: "trc-1",
  workflow_name: "checkout",
  status: "SUCCESS",
  started_at: "2026-07-04T00:00:00Z",
  finished_at: "2026-07-04T00:00:01Z",
  duration_ms: 100,
  cost_usd: 0.001,
  tokens_in: 10,
  tokens_out: 20,
  model_set: ["gpt-demo"],
  error_count: 0,
  event_count: 3,
  tags: ["prod"],
  env: "local",
  session_id: null,
  replay_of: null,
  capture_mode: "RECORD",
  score: 95,
  band: "sound",
  ...overrides,
});

test("filters by free text and field expressions", () => {
  const traces = [
    trace({ trace_id: "trc-checkout", workflow_name: "checkout", band: "sound", model_set: ["gpt-4.1"] }),
    trace({ trace_id: "trc-refund", workflow_name: "refund", band: "partial", model_set: ["claude"] }),
    trace({ trace_id: "trc-checkout-flow", workflow_name: "checkout flow", band: "sound", model_set: ["gpt-4.1-mini"] }),
  ];

  assert.deepEqual(filterTraceSummaries(traces, "refund").map((item) => item.trace_id), ["trc-refund"]);
  assert.deepEqual(
    filterTraceSummaries(traces, "workflow contains checkout and band = sound").map((item) => item.trace_id),
    ["trc-checkout", "trc-checkout-flow"],
  );
  assert.deepEqual(filterTraceSummaries(traces, "workflow contains \"checkout flow\"").map((item) => item.trace_id), [
    "trc-checkout-flow",
  ]);
  assert.deepEqual(filterTraceSummaries(traces, "model:claude").map((item) => item.trace_id), ["trc-refund"]);
});

test("filters tolerate missing array fields from runtime API drift", () => {
  const summary = trace({ trace_id: "trc-drift", workflow_name: "checkout" }) as unknown as Record<string, unknown>;
  summary.model_set = null;
  summary.tags = undefined;
  assert.deepEqual(filterTraceSummaries([summary as unknown as TraceSummary], "checkout").map((item) => item.trace_id), [
    "trc-drift",
  ]);
});

test("summarizes loaded trace rows for aggregate strip", () => {
  const stats = summarizeTraceSummaries([
    trace({ duration_ms: 10, cost_usd: 0.01 }),
    trace({ duration_ms: 200, cost_usd: 0.02, status: "ERROR", error_count: 1 }),
    trace({ duration_ms: 50, cost_usd: 0.03 }),
  ]);

  assert.equal(stats.count, 3);
  assert.equal(stats.errorCount, 1);
  assert.equal(Math.round(stats.errorRatePct), 33);
  assert.equal(stats.p95DurationMs, 200);
  assert.equal(stats.totalCostUsd, 0.06);
});
