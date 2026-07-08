import { useMemo, useState } from "react";

import type { DiffReport, ReplayCreatePayload, ReplaySession, ScoreResponse, TraceSummary } from "../lib/api-types.ts";
import {
  buildExperimentTree,
  experimentsAnswer,
  flattenExperimentTree,
  overrideSummary,
  replayGateState,
  traceLabel,
} from "../lib/experiments.ts";
import { DiffViewer } from "./DiffViewer.tsx";

interface ExperimentsPanelProps {
  project: string;
  traces: TraceSummary[];
  selectedTrace: TraceSummary | null;
  score: ScoreResponse | null;
  scoreLoading: boolean;
  replays: ReplaySession[];
  replayPending: boolean;
  replayError: Error | null;
  diffReport: DiffReport | null;
  diffLoading: boolean;
  diffError: Error | null;
  compareTraceId: string | null;
  draft: ReplayCreatePayload | null;
  onRunReplay: (payload: ReplayCreatePayload) => void;
  onSelectTrace: (traceId: string) => void;
  onOpenDiff: (traceA: string, traceB: string) => void;
}

export function ExperimentsPanel({
  project,
  traces,
  selectedTrace,
  score,
  scoreLoading,
  replays,
  replayPending,
  replayError,
  diffReport,
  diffLoading,
  diffError,
  compareTraceId,
  draft,
  onRunReplay,
  onSelectTrace,
  onOpenDiff,
}: ExperimentsPanelProps) {
  const [modelOverride, setModelOverride] = useState("");
  const [maxCost, setMaxCost] = useState("5.00");
  const [budgetError, setBudgetError] = useState<string | null>(null);
  const tree = useMemo(
    () => buildExperimentTree(traces, replays, selectedTrace?.trace_id ?? null),
    [replays, selectedTrace?.trace_id, traces],
  );
  const flatTree = useMemo(() => flattenExperimentTree(tree), [tree]);
  const gate = replayGateState(
    selectedTrace && score ? { ...selectedTrace, score: score.manifest.score, band: score.manifest.band } : selectedTrace,
  );
  const replayErrorCode = apiCode(replayError);
  const diffErrorCode = apiCode(diffError);

  const submitReplay = () => {
    if (!selectedTrace) return;
    const model = modelOverride.trim();
    const budget = Number(maxCost);
    if (maxCost.trim() === "" || !Number.isFinite(budget) || budget < 0) {
      setBudgetError("Enter a non-negative max cost.");
      return;
    }
    setBudgetError(null);
    const payload: ReplayCreatePayload = {
      trace_id: selectedTrace.trace_id,
      mode: "trace",
      max_cost_usd: budget,
      overrides: model ? { model_calls: { "*": { model } } } : {},
    };
    onRunReplay(payload);
  };

  return (
    <section className="experiments-panel">
      <header className="experiments-panel__header">
        <div>
          <p className="eyebrow">{project}</p>
          <h2>Experiments</h2>
          <span>{selectedTrace ? selectedTrace.trace_id : "No trace selected"}</span>
        </div>
        <span className={`gate-chip gate-chip--${gate.tone}`}>
          {scoreLoading ? "score loading" : gate.label}
        </span>
      </header>
      <p className="answer-strip">{experimentsAnswer(selectedTrace, diffReport, gate)}</p>

      <div className="experiments-grid">
        <section className="replay-card">
          <header>
            <strong>Replay launcher</strong>
            <span>{gate.detail}</span>
          </header>
          {selectedTrace ? (
            <>
              {draft && draft.trace_id === selectedTrace.trace_id ? (
                <div className="experiment-draft">
                  <strong>Draft from Health</strong>
                  <span>
                    Review before running. If the source trace is not replayable, the API returns
                    TLP-4031 and nothing runs.
                  </span>
                  <code>{JSON.stringify(draft.overrides ?? {}, null, 2)}</code>
                  <button
                    type="button"
                    className="primary-action"
                    disabled={replayPending}
                    onClick={() => onRunReplay(draft)}
                  >
                    {replayPending ? "Running" : "Run draft"}
                  </button>
                </div>
              ) : null}
              <div className="replay-card__fields">
                <label>
                  <span>Model override</span>
                  <input
                    value={modelOverride}
                    onChange={(event) => setModelOverride(event.target.value)}
                    placeholder="fake-new"
                  />
                </label>
                <label>
                  <span>Max cost</span>
                  <input
                    value={maxCost}
                    onChange={(event) => {
                      setMaxCost(event.target.value);
                      setBudgetError(null);
                    }}
                    inputMode="decimal"
                  />
                </label>
              </div>
              <button
                type="button"
                className="primary-action"
                disabled={replayPending}
                onClick={submitReplay}
              >
                {replayPending ? "Running" : "Run replay"}
              </button>
              {budgetError ? <p className="api-error">{budgetError}</p> : null}
              {gate.tone === "warning" ? (
                <p className="warning-copy">State-sensitive edits may diverge.</p>
              ) : null}
              {gate.tone === "pending" ? (
                <p className="muted-copy">Score pending — server will decide.</p>
              ) : null}
              {modelOverride.trim() ? (
                <p className="muted-copy">
                  Model overrides create new samples, not ledger-served replays.
                </p>
              ) : (
                <p className="muted-copy">Ledger-served events stay byte-derived from the recording.</p>
              )}
              {replayError ? (
                <p className="api-error">
                  {replayErrorCode ? `${replayErrorCode}: ` : ""}
                  {replayError.message}
                </p>
              ) : null}
            </>
          ) : (
            <p className="muted-copy">Select a trace to run an experiment.</p>
          )}
        </section>

        <section className="experiment-tree">
          <header>
            <strong>Experiment tree</strong>
            <span>{flatTree.length} traces</span>
          </header>
          {flatTree.length === 0 ? (
            <p className="muted-copy">No experiment tree yet.</p>
          ) : (
            flatTree.map((node) => (
              <article key={node.trace.trace_id} style={{ marginLeft: `${node.depth * 14}px` }}>
                <button
                  type="button"
                  className={node.trace.trace_id === selectedTrace?.trace_id ? "active" : ""}
                  onClick={() => onSelectTrace(node.trace.trace_id)}
                >
                  <strong>{traceLabel(node.trace)}</strong>
                  <span>{node.trace.replay_of ? "replay" : "root"}</span>
                </button>
                {node.trace.replay_of ? (
                  <button type="button" onClick={() => onOpenDiff(node.trace.replay_of!, node.trace.trace_id)}>
                    Diff parent
                  </button>
                ) : null}
                {node.sessions.map((session) => (
                  <div key={session.id} className="replay-session-row">
                    <span>{session.status}</span>
                    <code>{overrideSummary(session.overrides)}</code>
                    {session.result_trace ? (
                      <button
                        type="button"
                        onClick={() => onOpenDiff(session.original_trace, session.result_trace!)}
                      >
                        Diff
                      </button>
                    ) : null}
                  </div>
                ))}
              </article>
            ))
          )}
        </section>
      </div>

      {compareTraceId && selectedTrace ? (
        <p className="diff-context">
          Comparing <code>{selectedTrace.trace_id}</code> with <code>{compareTraceId}</code>
        </p>
      ) : null}
      <DiffViewer
        report={diffReport}
        loading={diffLoading}
        error={diffError ? `${diffErrorCode ? `${diffErrorCode}: ` : ""}${diffError.message}` : null}
      />
    </section>
  );
}

function apiCode(error: Error | null): string | null {
  if (!error) return null;
  const maybeApi = error as Error & { code?: string };
  return maybeApi.code ?? null;
}
