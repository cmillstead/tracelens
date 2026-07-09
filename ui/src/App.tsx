import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from "react";

import { ExperimentsPanel } from "./components/ExperimentsPanel.tsx";
import { HealthPanel } from "./components/HealthPanel.tsx";
import { Inspector } from "./components/Inspector.tsx";
import { ProfilerPanel } from "./components/ProfilerPanel.tsx";
import { ScoreRing } from "./components/ScoreRing.tsx";
import { TimelineCanvas } from "./components/TimelineCanvas.tsx";
import { TraceList } from "./components/TraceList.tsx";
import {
  ApiRequestError,
  createDiff,
  createReplay,
  getHealth,
  getProfile,
  getScore,
  getTrace,
  listReplays,
  listTraces,
  liveUrl,
  runRca,
  searchTraces,
  validateSearch,
} from "./lib/api.ts";
import type { ReplayCreatePayload, TlpEvent, TraceSummary } from "./lib/api-types.ts";
import { parseRouteUrl, routeHref, type RouteState } from "./lib/routing.ts";
import { timelineAnswer } from "./lib/timeline.ts";
import { buildTraceModel, firstNavigableTraceId, normalizeTlpEvent } from "./lib/trace-model.ts";
import { SEARCH_PRESETS, summarizeTraceSummaries, type SearchPreset } from "./lib/trace-list.ts";
import { resolveThemeMode, useUiPrefs, type ThemeMode } from "./lib/ui-store.ts";

const THEME_OPTIONS = [
  { label: "Auto", value: "auto" },
  { label: "Dark", value: "dark" },
  { label: "Light", value: "light" },
] satisfies { label: string; value: ThemeMode }[];

function parseRoute(): RouteState {
  return parseRouteUrl(window.location.href);
}

function useRouteState() {
  const [route, setRoute] = useState(parseRoute);
  useEffect(() => {
    const onPop = () => setRoute(parseRoute());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = useCallback((next: Partial<RouteState>) => {
    const merged = { ...parseRoute(), ...next };
    window.history.pushState(null, "", routeHref(merged));
    setRoute(parseRoute());
  }, []);
  return { route, navigate };
}

function usePrefersLight(): boolean {
  const [prefersLight, setPrefersLight] = useState(() =>
    typeof window === "undefined" || typeof window.matchMedia !== "function"
      ? false
      : window.matchMedia("(prefers-color-scheme: light)").matches,
  );

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = (event: MediaQueryListEvent) => setPrefersLight(event.matches);
    media.addEventListener("change", onChange);
    setPrefersLight(media.matches);
    return () => media.removeEventListener("change", onChange);
  }, []);

  return prefersLight;
}

function useLive(project: string, onFirstTrace: (traceId: string | null) => void) {
  const queryClient = useQueryClient();
  const [frames, setFrames] = useState<unknown[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const ws = new WebSocket(liveUrl(project));
    ws.addEventListener("open", () => {
      setConnected(true);
      ws.send("{}");
    });
    ws.addEventListener("close", () => setConnected(false));
    ws.addEventListener("message", (message) => {
      const frame = JSON.parse(String(message.data)) as {
        event?: TlpEvent;
        trace_finalized?: TraceSummary;
        type?: string;
      };
      if (frame.type === "ping") return;
      setFrames((current) => [frame, ...current].slice(0, 80));
      if (frame.event || frame.trace_finalized) {
        queryClient.invalidateQueries({ queryKey: ["traces", project] });
      }
      const traceId = firstNavigableTraceId(frame);
      if (traceId) onFirstTrace(traceId);
    });
    return () => ws.close();
  }, [onFirstTrace, project, queryClient]);

  return { connected, frames };
}

function durationLabel(trace: TraceSummary | null): string {
  if (!trace?.duration_ms) return "--";
  return trace.duration_ms < 1000
    ? `${Math.round(trace.duration_ms)}ms`
    : `${(trace.duration_ms / 1000).toFixed(2)}s`;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Unknown TraceLens API error";
}

function ErrorState({ title, message }: { title: string; message: string }) {
  return (
    <main className="empty-state">
      <div>
        <p className="eyebrow">TraceLens API</p>
        <h1>{title}</h1>
        <p>{message}</p>
      </div>
    </main>
  );
}

function EmptyState({ connected }: { connected: boolean }) {
  return (
    <main className="empty-state">
      <div>
        <p className="eyebrow">New project</p>
        <h1>Waiting for the first trace</h1>
        <p>
          Start your app with the Python SDK; this screen flips as soon as the
          first event arrives over the live channel.
        </p>
        <pre>{`import tracelens

tracelens.init(project="proj-1")

with tracelens.workflow("checkout", input={"order_id": "demo"}) as wf:
    with tracelens.step("rank-offers") as step:
        step.set_output({"offer": "starter"})
    wf.set_output({"ok": True})`}</pre>
        <span className={`live-dot${connected ? " live-dot--on" : ""}`}>
          {connected ? "live channel connected" : "connecting live channel"}
        </span>
      </div>
    </main>
  );
}

function LivePanel({ frames, connected }: { frames: unknown[]; connected: boolean }) {
  return (
    <section className="live-panel">
      <header>
        <strong>Live</strong>
        <span className={`live-dot${connected ? " live-dot--on" : ""}`}>
          {connected ? "connected" : "disconnected"}
        </span>
      </header>
      <div>
        {frames.length === 0 ? (
          <p>No live frames yet.</p>
        ) : (
          frames.map((frame, index) => (
            <pre key={index} className="json-block">
              {JSON.stringify(frame, null, 2)}
            </pre>
          ))
        )}
      </div>
    </section>
  );
}

export function App() {
  const { route, navigate } = useRouteState();
  const queryClient = useQueryClient();
  const theme = useUiPrefs((state) => state.theme);
  const setTheme = useUiPrefs((state) => state.setTheme);
  const prefersLight = usePrefersLight();
  const resolvedTheme = resolveThemeMode(theme, prefersLight);

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = resolvedTheme;
    document.documentElement.style.colorScheme = resolvedTheme;
  }, [resolvedTheme]);

  const onFirstTrace = useCallback((traceId: string | null) => {
    if (traceId && !parseRoute().traceId) navigate({ lens: "traces", traceId });
  }, [navigate]);
  const { connected, frames } = useLive(route.project, onFirstTrace);

  const tracesQuery = useQuery({
    queryKey: ["traces", route.project],
    queryFn: ({ signal }) => listTraces(route.project, signal),
  });

  const traces = tracesQuery.data?.data ?? [];
  const activeSearch = route.searchQuery?.trim() ?? "";
  const [traceFilter, setTraceFilter] = useState(activeSearch);
  const [searchValidation, setSearchValidation] = useState<{
    message: string;
    position: number | null;
  } | null>(null);
  const [compareTraceId, setCompareTraceId] = useState<string | null>(null);
  const [experimentDraft, setExperimentDraft] = useState<ReplayCreatePayload | null>(null);
  const [selectedHealthFindingId, setSelectedHealthFindingId] = useState<string | null>(null);

  useEffect(() => {
    setTraceFilter(activeSearch);
  }, [activeSearch]);

  useEffect(() => {
    const tql = traceFilter.trim();
    if (!tql) {
      setSearchValidation(null);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      validateSearch(route.project, tql, controller.signal)
        .then(() => setSearchValidation(null))
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          if (error instanceof ApiRequestError && error.code === "TLP-4004") {
            const position =
              typeof error.details?.position === "number" ? error.details.position : null;
            setSearchValidation({ message: error.message, position });
          } else {
            setSearchValidation({ message: errorMessage(error), position: null });
          }
        });
    }, 250);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [route.project, traceFilter]);

  const searchQuery = useQuery({
    queryKey: ["search", route.project, activeSearch],
    queryFn: ({ signal }) => searchTraces(route.project, activeSearch, signal),
    enabled: activeSearch.length > 0,
  });

  const visibleTraces = activeSearch ? searchQuery.data?.data ?? [] : traces;
  const traceStats = useMemo(() => summarizeTraceSummaries(visibleTraces), [visibleTraces]);
  const selectedTraceId = route.traceId ?? visibleTraces[0]?.trace_id ?? (activeSearch ? null : traces[0]?.trace_id ?? null);
  const detailQuery = useQuery({
    queryKey: ["trace", route.project, selectedTraceId],
    queryFn: ({ signal }) => getTrace(route.project, selectedTraceId!, signal),
    enabled: selectedTraceId !== null,
  });
  const scoreQuery = useQuery({
    queryKey: ["score", route.project, selectedTraceId],
    queryFn: ({ signal }) => getScore(route.project, selectedTraceId!, signal),
    enabled: selectedTraceId !== null,
  });
  const profileQuery = useQuery({
    queryKey: ["profile", route.project, selectedTraceId],
    queryFn: ({ signal }) => getProfile(route.project, selectedTraceId!, signal),
    enabled: selectedTraceId !== null && route.lens === "profiler",
  });
  const healthQuery = useQuery({
    queryKey: ["health", route.project],
    queryFn: ({ signal }) => getHealth(route.project, signal),
    enabled: route.lens === "health",
  });
  const replaysQuery = useQuery({
    queryKey: ["replays", route.project],
    queryFn: ({ signal }) => listReplays(route.project, undefined, signal),
    enabled: route.lens === "experiments",
  });
  const diffMutation = useMutation({
    mutationFn: ({ traceA, traceB }: { traceA: string; traceB: string }) =>
      createDiff(route.project, traceA, traceB),
  });
  const replayMutation = useMutation({
    mutationFn: (payload: ReplayCreatePayload) => createReplay(route.project, payload),
    onSuccess: (response) => {
      queryClient.invalidateQueries({ queryKey: ["traces", route.project] });
      queryClient.invalidateQueries({ queryKey: ["replays", route.project] });
      if (response.data.result_trace) {
        setCompareTraceId(response.data.result_trace);
        diffMutation.mutate({
          traceA: response.data.original_trace,
          traceB: response.data.result_trace,
        });
      }
    },
  });

  const trace = detailQuery.data?.data.summary ?? traces.find((item) => item.trace_id === selectedTraceId) ?? null;
  const traceFinalized = trace?.score !== null && trace?.score !== undefined;
  const rcaQuery = useQuery({
    queryKey: ["rca", route.project, selectedTraceId],
    queryFn: ({ signal }) => runRca(route.project, selectedTraceId!, null, signal),
    enabled: selectedTraceId !== null && route.lens === "traces" && traceFinalized,
  });
  const events = detailQuery.data?.data.events ?? [];
  const normalized = useMemo(() => events.map(normalizeTlpEvent), [events]);
  const model = useMemo(() => buildTraceModel(normalized), [normalized]);
  const selectedSpan = route.spanId
    ? model.rows.find((span) => span.spanId === route.spanId) ?? model.rows[0] ?? null
    : model.rows[0] ?? null;

  const openDiff = useCallback((traceA: string, traceB: string) => {
    setCompareTraceId(traceB);
    diffMutation.mutate({ traceA, traceB });
    navigate({ lens: "experiments", traceId: traceA, spanId: route.spanId });
  }, [diffMutation.mutate, navigate, route.spanId]);

  const submitSearch = useCallback(() => {
    if (searchValidation) return;
    const next = traceFilter.trim();
    navigate({ searchQuery: next || null, traceId: null, spanId: null });
  }, [navigate, searchValidation, traceFilter]);

  const selectSearchPreset = useCallback((preset: SearchPreset) => {
    setTraceFilter(preset.tql);
    setSearchValidation(null);
    navigate({ searchQuery: preset.tql, traceId: null, spanId: null });
  }, [navigate]);

  if (tracesQuery.isError) {
    return <ErrorState title="Could not load traces" message={errorMessage(tracesQuery.error)} />;
  }

  if (tracesQuery.isSuccess && traces.length === 0) {
    return <EmptyState connected={connected} />;
  }

  return (
    <div className="app-shell">
      <aside className="rail" aria-label="Navigation">
        <strong>TraceLens</strong>
        <button
          type="button"
          className={route.lens === "traces" ? "active" : ""}
          onClick={() => navigate({ lens: "traces", traceId: selectedTraceId, spanId: route.spanId })}
        >
          Timeline
        </button>
        <button
          type="button"
          className={route.lens === "profiler" ? "active" : ""}
          onClick={() => navigate({ lens: "profiler", traceId: selectedTraceId, spanId: route.spanId })}
          disabled={!selectedTraceId}
        >
          Profiler
        </button>
        <button
          type="button"
          className={route.lens === "experiments" ? "active" : ""}
          onClick={() => {
            setCompareTraceId(null);
            replayMutation.reset();
            diffMutation.reset();
            navigate({ lens: "experiments", traceId: selectedTraceId, spanId: route.spanId });
          }}
        >
          Experiments
        </button>
        <button
          type="button"
          className={route.lens === "health" ? "active" : ""}
          onClick={() => navigate({ lens: "health", traceId: selectedTraceId, spanId: route.spanId })}
        >
          Health
        </button>
        <button
          type="button"
          className={route.lens === "live" ? "active" : ""}
          onClick={() => navigate({ lens: "live" })}
        >
          Live
        </button>
        <div className="rail__spacer" />
        <div className="theme-toggle" role="group" aria-label="Theme">
          {THEME_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              aria-pressed={theme === option.value}
              className={theme === option.value ? "active" : ""}
              onClick={() => setTheme(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>
      </aside>
      <TraceList
        traces={visibleTraces}
        totalTraceCount={traces.length}
        filter={traceFilter}
        stats={traceStats}
        searchActive={activeSearch.length > 0}
        searchHasMore={Boolean(searchQuery.data?.cursor)}
        validationError={searchValidation?.message ?? null}
        validationPosition={searchValidation?.position ?? null}
        searchError={searchQuery.isError ? errorMessage(searchQuery.error) : null}
        presets={SEARCH_PRESETS}
        selectedTraceId={selectedTraceId}
        onFilterChange={setTraceFilter}
        onFilterSubmit={submitSearch}
        onPresetSelect={selectSearchPreset}
        onSelect={(traceId) => {
          setCompareTraceId(null);
          replayMutation.reset();
          diffMutation.reset();
          navigate({ lens: route.lens === "live" ? "traces" : route.lens, traceId, spanId: null });
        }}
      />
      <main className="workspace">
        <header className="trace-header">
          <div>
            <p className="eyebrow">{route.project}</p>
            <h1>{trace?.workflow_name || selectedTraceId || "Trace"}</h1>
            <span>{trace?.trace_id}</span>
          </div>
          <div className="trace-header__stats">
            <span className={`status-pill status-pill--${trace?.status ?? "UNKNOWN"}`}>
              {trace?.status ?? "LOADING"}
            </span>
            <span>{durationLabel(trace)}</span>
            <span>{trace?.event_count ?? 0} events</span>
            <ScoreRing
              score={scoreQuery.data?.data.manifest.score ?? trace?.score ?? null}
              band={scoreQuery.data?.data.manifest.band ?? trace?.band ?? null}
              deductions={scoreQuery.data?.data.manifest.deductions}
            />
            {scoreQuery.isError ? <span>Score unavailable</span> : null}
          </div>
        </header>
        {route.lens === "live" ? (
          <LivePanel frames={frames} connected={connected} />
        ) : route.lens === "experiments" ? (
          <ExperimentsPanel
            project={route.project}
            traces={traces}
            selectedTrace={trace}
            score={scoreQuery.data?.data ?? null}
            scoreLoading={scoreQuery.isLoading}
            replays={replaysQuery.data?.data ?? []}
            replayPending={replayMutation.isPending}
            replayError={replayMutation.error}
            diffReport={diffMutation.data?.data ?? null}
            diffLoading={diffMutation.isPending}
            diffError={diffMutation.error}
            compareTraceId={compareTraceId}
            draft={experimentDraft}
            onRunReplay={(payload) => {
              setExperimentDraft(null);
              replayMutation.mutate(payload);
            }}
            onSelectTrace={(traceId) => {
              setCompareTraceId(null);
              replayMutation.reset();
              diffMutation.reset();
              navigate({ lens: "experiments", traceId, spanId: null });
            }}
            onOpenDiff={openDiff}
          />
        ) : route.lens === "health" ? (
          <HealthPanel
            project={route.project}
            report={healthQuery.data?.data ?? null}
            loading={healthQuery.isLoading}
            error={healthQuery.error}
            selectedFindingId={selectedHealthFindingId}
            onSelectFinding={setSelectedHealthFindingId}
            onSelectEvidence={(traceId, spanId) => navigate({ lens: "traces", traceId, spanId })}
            onOpenExperimentDraft={(payload) => {
              setExperimentDraft(payload);
              setCompareTraceId(null);
              replayMutation.reset();
              diffMutation.reset();
              navigate({ lens: "experiments", traceId: payload.trace_id, spanId: route.spanId });
            }}
          />
        ) : route.lens === "profiler" ? (
          <ProfilerPanel
            report={profileQuery.data?.data ?? null}
            loading={profileQuery.isLoading}
            error={profileQuery.error}
            selectedSpanId={route.spanId}
            onSelectSpan={(spanId) => navigate({ lens: "profiler", traceId: selectedTraceId, spanId })}
          />
        ) : (
          <>
            <p className="answer-strip">{timelineAnswer(trace, model, rcaQuery.data?.data ?? null)}</p>
            {detailQuery.isError ? (
              <div className="error-panel">
                <strong>Could not load trace</strong>
                <span>{errorMessage(detailQuery.error)}</span>
              </div>
            ) : detailQuery.isLoading ? (
              <div className="skeleton">Loading trace…</div>
            ) : (
              <TimelineCanvas
                model={model}
                selectedSpanId={selectedSpan?.spanId ?? null}
                theme={resolvedTheme}
                onSelectSpan={(spanId) => navigate({ spanId })}
              />
            )}
            <div className="detail-grid">
              <section className="span-tree">
                <header>SpanTree</header>
                {model.rows.map((span) => (
                  <button
                    key={span.spanId}
                    type="button"
                    className={span.spanId === selectedSpan?.spanId ? "active" : ""}
                    style={{ paddingLeft: `${8 + span.depth * 14}px` }}
                    onClick={() => navigate({ spanId: span.spanId })}
                  >
                    <span className={`span-dot span-dot--${span.cls}`} />
                    <span>{span.name}</span>
                    {span.error ? <strong>error</strong> : null}
                  </button>
                ))}
              </section>
              <Inspector
                trace={trace}
                events={events}
                selectedSpan={selectedSpan}
                rcaReport={rcaQuery.data?.data ?? null}
                rcaLoading={rcaQuery.isLoading}
                rcaError={rcaQuery.error}
                onSelectSpan={(spanId) => navigate({ spanId })}
              />
            </div>
          </>
        )}
      </main>
    </div>
  );
}
