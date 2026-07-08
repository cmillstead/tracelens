import { useVirtualizer } from "@tanstack/react-virtual";
import { useRef } from "react";

import type { TraceSummary } from "../lib/api-types.ts";
import type { SearchPreset, TraceListStats } from "../lib/trace-list.ts";
import { searchAnswer } from "../lib/trace-list.ts";
import { ScoreRing } from "./ScoreRing.tsx";

interface TraceListProps {
  traces: TraceSummary[];
  totalTraceCount: number;
  filter: string;
  stats: TraceListStats;
  searchActive: boolean;
  searchHasMore: boolean;
  validationError: string | null;
  validationPosition: number | null;
  searchError: string | null;
  presets: SearchPreset[];
  selectedTraceId: string | null;
  onFilterChange: (value: string) => void;
  onFilterSubmit: () => void;
  onPresetSelect: (preset: SearchPreset) => void;
  onSelect: (traceId: string) => void;
}

function fmtMs(value: number | null | undefined): string {
  if (value == null) return "--";
  if (value < 1000) return `${Math.round(value)}ms`;
  return `${(value / 1000).toFixed(2)}s`;
}

function fmtCost(value: number | null | undefined): string {
  if (!value) return "$0";
  return value < 0.01 ? `$${value.toFixed(4)}` : `$${value.toFixed(2)}`;
}

export function TraceList({
  traces,
  totalTraceCount,
  filter,
  stats,
  searchActive,
  searchHasMore,
  validationError,
  validationPosition,
  searchError,
  presets,
  selectedTraceId,
  onFilterChange,
  onFilterSubmit,
  onPresetSelect,
  onSelect,
}: TraceListProps) {
  const parentRef = useRef<HTMLDivElement | null>(null);
  const rowVirtualizer = useVirtualizer({
    count: traces.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 56,
    overscan: 8,
  });

  return (
    <section className="trace-list" aria-label="Traces">
      <div className="trace-list__toolbar">
        <select
          aria-label="Search presets"
          value=""
          onChange={(event) => {
            const preset = presets.find((item) => item.label === event.currentTarget.value);
            if (preset) onPresetSelect(preset);
          }}
        >
          <option value="">Presets</option>
          {presets.map((preset) => (
            <option key={preset.label} value={preset.label}>
              {preset.label}
            </option>
          ))}
        </select>
        <input
          aria-label="TQL search"
          placeholder='status = failure and duration_ms > 5s'
          value={filter}
          onChange={(event) => onFilterChange(event.currentTarget.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") onFilterSubmit();
          }}
        />
        <button type="button" onClick={onFilterSubmit}>
          Run
        </button>
      </div>
      {searchActive ? (
        <p className="trace-list__answer">{searchAnswer(stats, filter, searchHasMore)}</p>
      ) : null}
      {validationError || searchError ? (
        <div className="trace-list__error" role="alert">
          <strong>{validationError ?? searchError}</strong>
          {validationPosition !== null ? <small>character {validationPosition}</small> : null}
        </div>
      ) : null}
      <div className="trace-list__aggregate" aria-label="Trace aggregates">
        <span>
          <strong>{stats.count}</strong>
          <small>{stats.count === totalTraceCount ? "shown" : `of ${totalTraceCount}`}</small>
        </span>
        <span>
          <strong>{stats.errorCount}</strong>
          <small>{Math.round(stats.errorRatePct)}% errors</small>
        </span>
        <span>
          <strong>{fmtMs(stats.p95DurationMs)}</strong>
          <small>p95</small>
        </span>
        <span>
          <strong>{fmtCost(stats.totalCostUsd)}</strong>
          <small>cost</small>
        </span>
      </div>
      <div className="trace-list__head">
        <span>Workflow</span>
        <span>Status</span>
        <span>Duration</span>
        <span>Cost</span>
        <span>Score</span>
      </div>
      <div ref={parentRef} className="trace-list__body">
        {traces.length === 0 ? (
          <div className="trace-list__empty">No traces match this filter.</div>
        ) : (
          <div style={{ height: `${rowVirtualizer.getTotalSize()}px`, position: "relative" }}>
            {rowVirtualizer.getVirtualItems().map((item) => {
              const trace = traces[item.index];
              const selected = trace.trace_id === selectedTraceId;
              return (
                <button
                  key={trace.trace_id}
                  type="button"
                  className={`trace-row${selected ? " trace-row--selected" : ""}`}
                  style={{ transform: `translateY(${item.start}px)` }}
                  onClick={() => onSelect(trace.trace_id)}
                >
                  <span className="trace-row__workflow">
                    <strong>{trace.workflow_name || trace.trace_id}</strong>
                    <small>{trace.trace_id}</small>
                  </span>
                  <span className={`status-pill status-pill--${trace.status ?? "UNKNOWN"}`}>
                    {trace.status ?? "UNKNOWN"}
                  </span>
                  <span>{fmtMs(trace.duration_ms)}</span>
                  <span>{fmtCost(trace.cost_usd)}</span>
                  <ScoreRing score={trace.score} band={trace.band} />
                </button>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
