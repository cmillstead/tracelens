import type { RcaReport, TraceSummary } from "./api-types.ts";
import type { TraceModel } from "./trace-model.ts";
import { formatMs } from "./profile.ts";
import { rcaAnswer } from "./rca.ts";

export function timelineAnswer(trace: TraceSummary | null, model: TraceModel, rcaReport: RcaReport | null = null): string {
  const rca = rcaAnswer(rcaReport);
  if (rca) return rca;
  if (!trace) return "Select a trace to inspect its recorded execution.";
  if (model.unterminated.length > 0) {
    return `${model.unterminated.length} ${plural(model.unterminated.length, "step")} did not finish, so timing is approximate.`;
  }
  const firstError = model.rows.find((span) => span.error);
  if (trace.status === "TIMEOUT") {
    return `This run timed out after ${model.rows.length} recorded ${plural(model.rows.length, "step")}.`;
  }
  if (trace.status === "CANCELLED") {
    return `This run was cancelled after ${model.rows.length} recorded ${plural(model.rows.length, "step")}.`;
  }
  if (firstError || trace.status === "ERROR") {
    const where = firstError?.name ?? trace.workflow_name ?? trace.trace_id;
    return `This run failed at ${where} after ${model.rows.length} recorded ${plural(model.rows.length, "step")}.`;
  }
  const modelCalls = model.rows.filter((span) => span.cls === "model").length;
  return `Completed in ${formatMs(trace.duration_ms)} across ${model.rows.length} steps with ${modelCalls} model call${modelCalls === 1 ? "" : "s"}.`;
}

function plural(count: number, word: string): string {
  return count === 1 ? word : `${word}s`;
}
