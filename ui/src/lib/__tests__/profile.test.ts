import { test } from "node:test";
import assert from "node:assert/strict";

import type { ProfileReport } from "../api-types.ts";
import {
  flameWidthPct,
  formatMs,
  formatTokens,
  formatUsd,
  profileAnswer,
  profileMetricContext,
  selectedProfileSpan,
} from "../profile.ts";
import { parseRouteUrl, routeHref } from "../routing.ts";

const report: ProfileReport = {
  summary: {
    duration_ms: 100,
    cost_usd: 0.0123,
    tokens_in: 1200,
    tokens_out: 40,
    span_count: 2,
    model_count: 1,
    tool_count: 0,
    retrieval_count: 0,
  },
  flame: [
    {
      span_id: "root",
      parent_span_id: null,
      name: "checkout",
      body_type: "workflow_start",
      span_class: "step",
      boundary_id: "workflow:checkout",
      actor_id: "main",
      depth: 0,
      start_ms: 0,
      end_ms: 100,
      duration_ms: 100,
      duration_source: "wall_time",
      self_ms: 20,
      cost_usd: 0,
      tokens_in: 0,
      tokens_out: 0,
      status: "SUCCESS",
      effect: "PURE",
    },
    {
      span_id: "model",
      parent_span_id: "root",
      name: "claude-sonnet-4-5",
      body_type: "model_request",
      span_class: "model",
      boundary_id: "model:anthropic.messages",
      actor_id: "main",
      depth: 1,
      start_ms: 10,
      end_ms: 90,
      duration_ms: 80,
      duration_source: "metrics",
      self_ms: 80,
      cost_usd: 0.0123,
      tokens_in: 1200,
      tokens_out: 40,
      status: "SUCCESS",
      effect: "EXTERNAL",
    },
  ],
  critical_path: {
    span_ids: ["root", "model"],
    duration_ms: 100,
    confidence: "low",
    caveats: ["observed critical path"],
    segments: [
      { span_id: "root", duration_ms: 100, self_ms: 20 },
      { span_id: "model", duration_ms: 80, self_ms: 80 },
    ],
  },
  parallelism: [],
  context_growth: [
    {
      span_id: "model",
      boundary_id: "model:anthropic.messages",
      model: "claude-sonnet-4-5",
      tokens_in: 1200,
      tokens_out: 40,
      total_tokens: 1240,
      limit: null,
      near_limit: false,
    },
  ],
  cost_breakdown: {
    by_class: [{ key: "model", cost_usd: 0.0123 }],
    by_boundary: [{ key: "model:anthropic.messages", cost_usd: 0.0123 }],
  },
  meta: {
    algorithm_version: "test",
    confidence: "low",
    caveats: [],
    counters: {},
    truncation: {},
    caps: {},
  },
};

test("profile helpers format bounded values and select stable fallback span", () => {
  assert.equal(formatMs(999), "999ms");
  assert.equal(formatMs(1500), "1.50s");
  assert.equal(formatUsd(0.0012), "$0.0012");
  assert.equal(formatTokens(1240), "1.2k");
  assert.equal(selectedProfileSpan(report, "model")?.span_id, "model");
  assert.equal(selectedProfileSpan(report, "missing")?.span_id, "root");
  assert.equal(flameWidthPct(report.flame[1], report), 80);
  assert.equal(profileAnswer(report), "100% of this run's time went to checkout.");
  assert.equal(profileMetricContext(report, "duration"), "100% in observed critical path");
  assert.equal(profileMetricContext(report, "cost"), "100% from model");
  assert.equal(profileMetricContext(report, "tokens"), "1200 in / 40 out");
  assert.equal(profileMetricContext(report, "spans"), "1 boundary span");
  assert.equal(profileMetricContext(report, "models"), "one model call");
});

test("profiler route shares Timeline span param", () => {
  const parsed = parseRouteUrl("http://localhost/p/proj-1/traces/trc-1/profile?span=span-model");
  assert.deepEqual(parsed, {
    project: "proj-1",
    traceId: "trc-1",
    lens: "profiler",
    spanId: "span-model",
    searchQuery: null,
  });
  assert.equal(
    routeHref({ ...parsed, lens: "traces" }),
    "/p/proj-1/traces/trc-1?span=span-model",
  );
  assert.equal(
    routeHref({ ...parsed, spanId: "span-other" }),
    "/p/proj-1/traces/trc-1/profile?span=span-other",
  );
});
