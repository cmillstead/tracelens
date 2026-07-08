import type { DiffReport, ReplaySession, TraceSummary } from "./api-types.ts";
import { formatUsd } from "./profile.ts";

export type ReplayGateTone = "pending" | "blocked" | "warning" | "ready";

export interface ReplayGateState {
  tone: ReplayGateTone;
  label: string;
  detail: string;
}

export interface ExperimentTreeNode {
  trace: TraceSummary;
  depth: number;
  children: ExperimentTreeNode[];
  sessions: ReplaySession[];
}

export function replayGateState(trace: TraceSummary | null): ReplayGateState {
  if (trace?.capture_mode === "OBSERVE" || trace?.score === 0 || trace?.band === "observe") {
    return {
      tone: "blocked",
      label: "observe capture",
      detail: "server will return TLP-4031",
    };
  }
  if (trace === null || trace.score === null || trace.band === null) {
    return {
      tone: "pending",
      label: "score pending",
      detail: "server will decide",
    };
  }
  if (trace.band === "partial") {
    return {
      tone: "warning",
      label: "partial replay",
      detail: "state-sensitive edits may diverge",
    };
  }
  if (trace.band === "sound") {
    return {
      tone: "ready",
      label: "sound replay",
      detail: "overrides enabled",
    };
  }
  return {
    tone: "blocked",
    label: "experiment-only",
    detail: "server will decide which replay modes are allowed",
  };
}

export function ultimateAncestor(traceId: string, traces: TraceSummary[]): string {
  const byId = new Map(traces.map((trace) => [trace.trace_id, trace]));
  const seen = new Set<string>();
  let current = traceId;
  while (!seen.has(current)) {
    seen.add(current);
    const parent = byId.get(current)?.replay_of;
    if (!parent || !byId.has(parent)) break;
    current = parent;
  }
  return current;
}

export function buildExperimentTree(
  traces: TraceSummary[],
  sessions: ReplaySession[],
  selectedTraceId: string | null,
): ExperimentTreeNode | null {
  if (selectedTraceId === null) return null;
  const rootId = ultimateAncestor(selectedTraceId, traces);
  const related = traces.filter((trace) => ultimateAncestor(trace.trace_id, traces) === rootId);
  const byParent = new Map<string | null, TraceSummary[]>();
  for (const trace of related) {
    const parent = trace.trace_id === rootId ? null : trace.replay_of;
    const key = parent && related.some((item) => item.trace_id === parent) ? parent : null;
    byParent.set(key, [...(byParent.get(key) ?? []), trace]);
  }
  for (const children of byParent.values()) {
    children.sort((a, b) => a.started_at.localeCompare(b.started_at) || a.trace_id.localeCompare(b.trace_id));
  }
  const sessionsByTrace = new Map<string, ReplaySession[]>();
  for (const session of sessions) {
    sessionsByTrace.set(session.original_trace, [
      ...(sessionsByTrace.get(session.original_trace) ?? []),
      session,
    ]);
  }

  function build(trace: TraceSummary, depth: number): ExperimentTreeNode {
    return {
      trace,
      depth,
      sessions: sessionsByTrace.get(trace.trace_id) ?? [],
      children: (byParent.get(trace.trace_id) ?? []).map((child) => build(child, depth + 1)),
    };
  }

  const root = related.find((trace) => trace.trace_id === rootId);
  return root ? build(root, 0) : null;
}

export function flattenExperimentTree(root: ExperimentTreeNode | null): ExperimentTreeNode[] {
  if (root === null) return [];
  return [root, ...root.children.flatMap((child) => flattenExperimentTree(child))];
}

export function formatDelta(value: number | null, unit = ""): string {
  if (value === null) return "--";
  const sign = value > 0 ? "+" : "";
  const magnitude =
    Number.isInteger(value) ? String(value) : Math.abs(value) < 1 ? value.toFixed(4) : value.toFixed(2);
  return `${sign}${magnitude}${unit}`;
}

export function traceLabel(trace: TraceSummary): string {
  return trace.workflow_name || trace.trace_id;
}

export function overrideSummary(overrides: string | null | undefined): string {
  if (!overrides) return "ledger replay";
  try {
    const parsed = JSON.parse(overrides) as { model_calls?: Record<string, { model?: string }> };
    const modelCalls = parsed.model_calls ?? {};
    const first = Object.values(modelCalls).find((item) => item.model);
    return first?.model ? `model -> ${first.model}` : "ledger replay";
  } catch {
    return "custom replay";
  }
}

export function experimentsAnswer(
  selectedTrace: TraceSummary | null,
  diffReport: DiffReport | null,
  gate: ReplayGateState,
): string {
  if (diffReport) {
    const delta = diffReport.summary.cost_usd.delta;
    const changed = diffReport.summary.spans.changed + diffReport.summary.spans.added + diffReport.summary.spans.removed;
    const costPhrase =
      delta === null || delta === 0
        ? "left cost unchanged"
        : `${delta < 0 ? "cut" : "raised"} cost ${formatUsd(Math.abs(delta))}`;
    return `This experiment affected ${changed} ${changed === 1 ? "span" : "spans"} and ${costPhrase}.`;
  }
  if (!selectedTrace) return "Select a trace to draft a replay experiment.";
  if (gate.tone === "blocked") return "This trace cannot run overrides; the server will reject unsafe replay modes.";
  if (gate.tone === "pending") return "Score is pending, so the server will decide which experiment modes are allowed.";
  if (gate.tone === "warning") return "Model experiments are available, but state-sensitive edits may diverge.";
  return "This trace is ready for replay experiments with server-enforced gates.";
}
