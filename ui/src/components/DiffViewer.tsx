import type { DeltaValue, DiffFieldChange, DiffReport, DiffSpan } from "../lib/api-types.ts";
import { formatDelta } from "../lib/experiments.ts";

interface DiffViewerProps {
  report: DiffReport | null;
  loading: boolean;
  error: string | null;
}

export function DiffViewer({ report, loading, error }: DiffViewerProps) {
  if (loading) {
    return <section className="diff-viewer skeleton">Loading diff...</section>;
  }
  if (error) {
    return (
      <section className="diff-viewer error-panel">
        <strong>Could not load diff</strong>
        <span>{error}</span>
      </section>
    );
  }
  if (report === null) {
    return (
      <section className="diff-viewer diff-viewer--empty">
        <strong>Select an experiment result</strong>
        <span>Replay results and manual selections open a bounded DiffReport here.</span>
      </section>
    );
  }

  return (
    <section className="diff-viewer">
      <header className="diff-viewer__header">
        <div>
          <p className="eyebrow">Diff</p>
          <h2>{report.summary.trace_a} {"->"} {report.summary.trace_b}</h2>
        </div>
        <span>{report.meta.alignment_mode}</span>
      </header>
      <div className="diff-summary">
        <DeltaCard label="Cost" value={report.summary.cost_usd} unit="$" prefixUnit />
        <DeltaCard label="Duration" value={report.summary.duration_ms} unit="ms" />
        <DeltaCard label="Tokens in" value={report.summary.tokens.in} />
        <DeltaCard label="Tokens out" value={report.summary.tokens.out} />
        <DeltaCard label="Score" value={report.summary.score} />
        <article>
          <span>Changed spans</span>
          <strong>{report.summary.spans.changed}</strong>
          <small>{report.summary.spans.added} added / {report.summary.spans.removed} removed</small>
        </article>
      </div>
      <div className="diff-spans">
        {report.spans.map((span, index) => (
          <SpanDiffRow key={`${span.a_span_id ?? "none"}:${span.b_span_id ?? "none"}:${index}`} span={span} />
        ))}
      </div>
    </section>
  );
}

function DeltaCard({
  label,
  value,
  unit = "",
  prefixUnit = false,
}: {
  label: string;
  value: DeltaValue;
  unit?: string;
  prefixUnit?: boolean;
}) {
  const delta = value.delta;
  const rendered = prefixUnit && delta !== null
    ? `${delta > 0 ? "+" : delta < 0 ? "-" : ""}${unit}${Math.abs(delta).toFixed(4)}`
    : formatDelta(delta, unit);
  return (
    <article>
      <span>{label}</span>
      <strong>{rendered}</strong>
      <small>{formatEndpoint(value.a, unit, prefixUnit)} {"->"} {formatEndpoint(value.b, unit, prefixUnit)}</small>
    </article>
  );
}

function formatEndpoint(value: number | null, unit: string, prefixUnit: boolean): string {
  if (value === null) return "--";
  if (prefixUnit) return `${unit}${value.toFixed(4)}`;
  return `${Number.isInteger(value) ? value : value.toFixed(2)}${unit}`;
}

function SpanDiffRow({ span }: { span: DiffSpan }) {
  const changed = span.kind !== "matched" || span.changes.length > 0;
  return (
    <article className={`diff-span diff-span--${span.kind}${changed ? " diff-span--changed" : ""}`}>
      <header>
        <strong>{span.a_span_id ?? "added"} {"->"} {span.b_span_id ?? "removed"}</strong>
        <span>{span.kind}</span>
      </header>
      {span.changes.length === 0 ? (
        <p>No field changes.</p>
      ) : (
        <div className="diff-fields">
          {span.changes.map((change, index) => (
            <FieldChangeView key={`${change.field}:${change.type}:${index}`} change={change} />
          ))}
        </div>
      )}
    </article>
  );
}

function FieldChangeView({ change }: { change: DiffFieldChange }) {
  return (
    <section className={`diff-field diff-field--${change.type}`}>
      <header>
        <strong>{change.field}</strong>
        <span>{change.type}</span>
      </header>
      {change.type === "text_diff" && change.diff ? (
        <pre className="diff-pre">{change.diff}</pre>
      ) : change.type === "json_diff" && change.json_patch ? (
        <JsonPatchSummary change={change} />
      ) : change.type === "doc_set_diff" ? (
        <DocSetSummary change={change} />
      ) : (
        <div className="diff-ab">
          <ValueBox label="A" value={change.a} />
          <ValueBox label="B" value={change.b} />
        </div>
      )}
    </section>
  );
}

function JsonPatchSummary({ change }: { change: DiffFieldChange }) {
  const patch = change.json_patch;
  if (!patch) return null;
  const visibleOps = patch.ops.slice(0, 8);
  return (
    <>
      <div className="diff-chips">
        <span>{patch.ops_total} ops</span>
        <span>showing {visibleOps.length} of {patch.ops_total}</span>
        <span>{patch.ops_ref_only} ref-only</span>
        {patch.ops_omitted ? <span>{patch.ops_omitted} omitted</span> : null}
        {patch.truncated ? <span>bounded</span> : null}
      </div>
      <pre className="json-block">{JSON.stringify(visibleOps, null, 2)}</pre>
    </>
  );
}

function DocSetSummary({ change }: { change: DiffFieldChange }) {
  return (
    <div className="doc-diff-grid">
      <ValueBox label="Added" value={change.added_docs ?? []} />
      <ValueBox label="Removed" value={change.removed_docs ?? []} />
      <ValueBox label="Score changes" value={change.score_changes ?? []} />
    </div>
  );
}

function ValueBox({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="diff-value">
      <span>{label}</span>
      <pre>{formatValue(value)}</pre>
    </div>
  );
}

function formatValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "--";
  return JSON.stringify(value, null, 2);
}
