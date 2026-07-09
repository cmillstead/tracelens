import { test } from "node:test";
import assert from "node:assert/strict";

import type { RcaReport, TraceSummary } from "../api-types.ts";
import { timelineAnswer } from "../timeline.ts";
import type { TraceModel } from "../trace-model.ts";

const trace: TraceSummary = {
  trace_id: "trc-1",
  workflow_name: "checkout",
  status: "SUCCESS",
  started_at: "2026-07-08T10:00:00.000Z",
  finished_at: "2026-07-08T10:00:01.000Z",
  duration_ms: 1000,
  cost_usd: 0,
  tokens_in: 0,
  tokens_out: 0,
  model_set: [],
  error_count: 0,
  event_count: 2,
  tags: [],
  env: "test",
  session_id: null,
  replay_of: null,
  capture_mode: "RECORD",
  score: 100,
  band: "sound",
};

function model(overrides: Partial<TraceModel> = {}): TraceModel {
  return {
    rows: [
      {
        spanId: "root",
        parentSpanId: null,
        name: "checkout",
        cls: "step",
        actorId: "main",
        depth: 0,
        row: 0,
        t0: 0,
        t1: 1000,
        error: false,
        markers: [],
        children: [],
      },
      {
        spanId: "model",
        parentSpanId: "root",
        name: "draft",
        cls: "model",
        actorId: "main",
        depth: 1,
        row: 1,
        t0: 100,
        t1: 900,
        error: false,
        markers: [],
        children: [],
      },
    ],
    roots: [],
    unterminated: [],
    actorLanes: new Map([["main", 0]]),
    tMin: 0,
    tMax: 1000,
    ...overrides,
  };
}

test("timelineAnswer is generated from trace status and model rows", () => {
  assert.equal(
    timelineAnswer(trace, model()),
    "Completed in 1.00s across 2 steps with 1 model call.",
  );
  assert.equal(
    timelineAnswer({ ...trace, status: "ERROR" }, model({ rows: [{ ...model().rows[0], error: true }] })),
    "This run failed at checkout after 1 recorded step.",
  );
  assert.equal(
    timelineAnswer({ ...trace, status: "TIMEOUT" }, model({ rows: [model().rows[0]] })),
    "This run timed out after 1 recorded step.",
  );
  assert.equal(
    timelineAnswer({ ...trace, status: "TIMEOUT" }, model({ rows: [{ ...model().rows[0], error: true }] })),
    "This run timed out after 1 recorded step.",
  );
  assert.equal(
    timelineAnswer({ ...trace, status: "CANCELLED" }, model({ rows: [model().rows[0], model().rows[1]] })),
    "This run was cancelled after 2 recorded steps.",
  );
  assert.equal(
    timelineAnswer(trace, model({ unterminated: [model().rows[1]] })),
    "1 step did not finish, so timing is approximate.",
  );
});

test("timelineAnswer prefers deterministic RCA answer when findings exist", () => {
  const rca: RcaReport = {
    answer: "Likely cause: Retrieval returned no documents.",
    summary: { trace_id: "trc-1", finding_count: 1, critical: 0, warning: 1, info: 0 },
    findings: [
      {
        rule_id: "R-RETRIEVAL-THRESHOLD",
        severity: "warning",
        confidence: "likely",
        question: "why_failed",
        title: "Retrieval threshold filtered every candidate",
        verdict: "Retrieval returned no documents.",
        mechanism: "post_filter_count=0",
        suggestion: null,
        evidence_count: 1,
        evidence: [
          {
            trace_id: "trc-1",
            span_id: "retrieval",
            field: "retrieval.threshold",
            value: "0.4",
            comparison: "below threshold",
          },
        ],
      },
    ],
    meta: {
      algorithm_version: "s3.3.trace-rca.v1",
      rules_version: 1,
      question: null,
      event_count: 3,
      cache_key_fields: ["trace_id", "rules_version", "event_count", "question"],
      sort: { severity: { critical: 0 }, confidence: { certain: 0 } },
      caveats: [],
      caps: { cache_entries: 128 },
    },
  };

  assert.equal(timelineAnswer(trace, model(), rca), rca.answer);
});
