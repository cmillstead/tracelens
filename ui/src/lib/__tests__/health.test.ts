import { test } from "node:test";
import assert from "node:assert/strict";

import type { HealthReport } from "../api-types.ts";
import {
  draftFromHealthTemplate,
  evidenceHref,
  healthAnswer,
  healthGlossaryComplete,
  selectedHealthFinding,
} from "../health.ts";
import { parseRouteUrl, routeHref } from "../routing.ts";

const report: HealthReport = {
  answer: "1 recurring issue in the last 2 runs; biggest: retrieval returns nothing in 50% of them.",
  summary: {
    finding_count: 1,
    affected_trace_count: 1,
    trace_count: 2,
    critical: 0,
    warning: 1,
    info: 0,
  },
  findings: [
    {
      finding_id: "h-1",
      rule_id: "H-RETRIEVAL-EMPTY-THRESHOLD",
      severity: "warning",
      confidence: "certain",
      title: "Retrieval returned nothing",
      verdict: "Retrieval returned no documents, so the model may be answering without needed context.",
      mechanism: "RetrievalEnd.post_filter_count=0 and the best candidate score is below threshold.",
      suggestion: "Inspect the retrieval threshold, query, filters, and index pins.",
      affected_trace_count: 1,
      affected_trace_pct: 50,
      evidence_count: 1,
      evidence: [
        {
          trace_id: "trc-1",
          span_id: "span-retrieval",
          field: "retrieval.threshold",
          value: 0.74,
          comparison: "top 0.740 < threshold 0.750",
        },
      ],
      experiment_template: {
        kind: "retrieval_threshold",
        label: "Try a lower retrieval threshold",
        payload: {
          trace_id: "trc-1",
          mode: "trace",
          overrides: { retrievals: { "span-retrieval": { threshold: 0.739 } } },
        },
      },
    },
  ],
  meta: {
    rules_version: 1,
    scope: "latest_non_replay_traces",
    trace_cap: 200,
    truncated: false,
    caveats: ["Replay traces are excluded so experiments do not skew production health."],
    counters: { replay_traces_excluded: 10 },
  },
};

test("health route preserves trace and span context", () => {
  const parsed = parseRouteUrl("http://localhost/p/proj-1/health?trace=trc-1&span=span-retrieval");
  assert.deepEqual(parsed, {
    project: "proj-1",
    traceId: "trc-1",
    lens: "health",
    spanId: "span-retrieval",
    searchQuery: null,
  });
  assert.equal(routeHref(parsed), "/p/proj-1/health?trace=trc-1&span=span-retrieval");
  assert.equal(
    routeHref({ ...parsed, lens: "traces" }),
    "/p/proj-1/traces/trc-1?span=span-retrieval",
  );
});

test("health helpers keep answer, selection, glossary, and evidence links stable", () => {
  assert.equal(healthAnswer(report), report.answer);
  assert.equal(selectedHealthFinding(report, null)?.finding_id, "h-1");
  assert.equal(selectedHealthFinding(report, "missing")?.finding_id, "h-1");
  assert.equal(healthGlossaryComplete(), true);
  assert.equal(
    evidenceHref("proj-1", report.findings[0].evidence[0]),
    "/p/proj-1/traces/trc-1?span=span-retrieval",
  );
});

test("health experiment templates become draft replay payloads only", () => {
  const draft = draftFromHealthTemplate(report.findings[0].experiment_template);
  assert.deepEqual(draft, report.findings[0].experiment_template?.payload);
  assert.equal(draft?.trace_id, "trc-1");
  assert.equal(draftFromHealthTemplate(undefined), null);
});
