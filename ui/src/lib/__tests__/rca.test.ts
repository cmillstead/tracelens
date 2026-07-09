import { test } from "node:test";
import assert from "node:assert/strict";

import type { RcaReport } from "../api-types.ts";
import { rcaAnswer, rcaFindingsForSpan, rcaGlossaryComplete } from "../rca.ts";

const report: RcaReport = {
  answer: "Likely cause: The model asked for a tool, but the trace has no matching tool execution.",
  summary: { trace_id: "trc-1", finding_count: 2, critical: 0, warning: 2, info: 0 },
  findings: [
    {
      rule_id: "R-TOOL-IGNORED",
      severity: "warning",
      confidence: "possible",
      question: "why_tool_ignored",
      title: "Tool request did not execute",
      verdict: "The model asked for a tool, but the trace has no matching tool execution.",
      mechanism: "ModelResponse.tool_calls has no matching ToolStart.",
      suggestion: "Check tool routing.",
      evidence_count: 1,
      evidence: [
        {
          trace_id: "trc-1",
          span_id: "model",
          field: "model_response.tool_calls",
          value: "format_ticket",
          comparison: "no corroborating signal",
        },
      ],
    },
    {
      rule_id: "R-UNTERMINATED",
      severity: "warning",
      confidence: "certain",
      question: "why_failed",
      title: "Span did not finish",
      verdict: "A recorded step never ended.",
      mechanism: "START with no END.",
      suggestion: "Check close paths.",
      evidence_count: 1,
      evidence: [
        {
          trace_id: "trc-1",
          span_id: "step",
          field: "phase",
          value: "START",
          comparison: "no matching END",
        },
      ],
    },
  ],
  meta: {
    algorithm_version: "s3.3.trace-rca.v1",
    rules_version: 1,
    question: null,
    event_count: 8,
    cache_key_fields: ["trace_id", "rules_version", "event_count", "question"],
    sort: { severity: { critical: 0, warning: 1 }, confidence: { certain: 0, possible: 2 } },
    caveats: [],
    caps: { cache_entries: 128 },
  },
};

test("RCA helpers keep answer, span filtering, and glossary coverage stable", () => {
  assert.equal(rcaAnswer(report), report.answer);
  assert.deepEqual(
    rcaFindingsForSpan(report, "model", false).map((finding) => finding.rule_id),
    ["R-TOOL-IGNORED"],
  );
  assert.equal(rcaFindingsForSpan(report, "root", true).length, 2);
  assert.equal(rcaFindingsForSpan(null, "model", false).length, 0);
  assert.equal(rcaGlossaryComplete(), true);
});
