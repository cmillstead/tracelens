<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part VI — Surfaces

## 21. UI

Polished commercial web app: Chrome-DevTools density, product-grade finish. One React codebase for local and cloud (feature-flagged via `/api/v2/meta`).

### 21.1 Design system

Tokens (`ui/src/theme/tokens.css`): dark default + complete light theme (auto + toggle). Zinc neutrals, indigo accent; semantic: success emerald, failure rose, warning amber, replay violet, ledger-served slate-hatched. Span-class colors used consistently everywhere: model indigo, tool cyan, retrieval teal, router orange, validation amber, memory purple, cache lime, state slate, input pink, error rose, step gray. Inter UI / JetBrains Mono payloads; 13px base, 4px grid. shadcn/ui base + custom `Timeline`, `FlameGraph`, `SpanTree`, `PayloadViewer`, `DiffViewer`, `TQLInput`, `ScoreRing`, `DivergenceView`, `ExperimentTree`. Full keyboard: ⌘K palette; `j/k` spans, `enter` expand, `d` diff, `r` replay, `/` search, `g t/p/e/h` lens jumps. WCAG 2.1 AA. 120ms ease-out transitions; skeletons, never spinners for lists; optimistic annotations; designed empty states — the new-project state shows the SDK snippet with a live "waiting for first event…" indicator that flips to the trace on arrival (onboarding wow-moment).

### 21.2 Navigation — lenses, not pages

Left rail: **Timeline · Profiler · Experiments · Health · Search · Live**. Lens switches preserve context: the selected trace/span carries across (select a slow span in Timeline → jump to Profiler → it's highlighted on the critical path). Routes:

```text
/onboarding                     3-step: create project → snippet → first trace detected
/p/{proj}/traces                trace list (Search lens)
/p/{proj}/traces/{id}?span=     Timeline lens, deep-linkable selection
/p/{proj}/traces/{id}/profile   Profiler lens
/p/{proj}/experiments           replay history + experiment trees
/p/{proj}/diff?a=&b=            Diff view
/p/{proj}/health                Health lens
/p/{proj}/live                  live tail
/p/{proj}/insights              aggregate charts
/p/{proj}/settings              retention, saved searches, keys
/s/{token}                      public shared trace (read-only)
/settings/{org|members|billing|sso}      cloud/ee
```

### 21.3 Trace list (Search lens)

TQL bar (CodeMirror 6: syntax highlighting, autocomplete from project vocabulary — fields, event types, models, boundaries — error squiggles via `/search/validate`, saved-search dropdown with §20 presets). Aggregate strip: sparkline cards (runs/hr, error rate, p50/p95, cost/day) that inject TQL on click. Virtualized table: status dot, workflow, started, duration bar (log-scaled vs project p95), cost, tokens, model chips, env, errors, **ScoreRing**, replay badge. Multi-select → "Diff selected (2)". Cursor infinite scroll; live-update toggle (WS) with prepend highlight.

### 21.4 Timeline lens (core screen)

Header: workflow, status pill, duration/cost/tokens, tags, env, ScoreRing with expandable deduction list + "how to raise this" checklist (generated from deductions — the instrumentation growth loop), `replay_of` link, actions [Ask AI] [Freeze] [Replay] [Diff vs…] [Share] [Export] [Annotate].

**Canvas waterfall** (top 40%, resizable): X=time, rows=spans in tree order, indent=depth, color=class, hatched=ledger-served, red edge=error; diamond markers on parent rows for POINT events (router/cache/state/log); actor swim-lane tint for concurrent branches. Zoom/pan/minimap/fit; hover tooltip; click selects (syncs tree+inspector+URL). Single canvas, DPR-scaled, viewport culling, interval-index hit-testing; 60fps at 10k spans.

**SpanTree** (left 280px): collapsible, type icons, durations, error badges, filter box.
**Inspector tabs**: Overview (envelope, metrics, determinism/effect chips, attributes) · Input/Output (PayloadViewer: pretty JSON with collapse; chat renderer for messages — role-colored bubbles, markdown, tool-call blocks; doc-list renderer with score bars vs threshold line; embeddings summarized; CAS blobs lazy-loaded with preview) · Raw (exact proto-JSON, copy) · Provenance (derived_from graph, click-through to source spans) · RCA (findings touching this span) · Annotations.
**Ask-AI drawer** (380px): SSE chat; suggested questions seeded from RCA findings; `[span:…]` citations as chips that highlight/scroll the waterfall.

### 21.5 Profiler lens

Flame graph (shared canvas renderer): width = time | cost | tokens (toggle). Critical-path highlight from happens-before analysis; parallelizable pairs (sequential lamport, no dataflow edge) get "what-if" chips showing projected latency. Context-growth chart (tokens_in per model call, overflow line from pins). Cost sunburst by boundary hierarchy. Aggregate mode over TQL-filtered sets (p50/p95).

### 21.6 Experiments lens

Replay launcher: score badge gates controls by band (experiment-only traces show stub-mode only, with explanation); mode selector (simulate / harnessed instructions); override editors — model dropdown grouped by provider, temperature slider, system-prompt diff editor, retrieved-docs editor, tool-output JSON editor, router threshold input, memory kv editor; estimated cost; [Run]. Progress via WS → auto-open Diff on completion. **DivergenceView**: recorded-vs-actual input at first divergent call, policy applied, realignment chain. **ExperimentTree**: replay_of edges as a Git-graph; nodes labeled by override summary ("model→haiku", "temp 0.7→0.2"); any two nodes diffable — "traces as commits" made tangible. Sandbox sessions: live list of running harnessed sandboxes, their traces streaming into Timeline in real time.

### 21.7 Health lens

Findings table (severity, rule, evidence count, % affected traces, trend sparkline); detail = explanation + evidence spans (deep-link) + suggested fix + **"open as experiment"** where the fix is replayable (threshold change → pre-filled replay). Project health score over time with deploy annotations (git SHA changes from EnvManifests).

### 21.8 Diff view & Live

Diff: A/B summary cards with delta chips; aligned span list expandable to per-field diffs (Monaco read-only for prompt diffs; doc-set diff with score-delta arrows; numeric % badges); filters [All|Changed|Added/Removed|Cost|Latency]; synchronized-timelines toggle with hover-connected aligned spans. Live: WS feed of in-flight traces as growing mini-timelines; pause/resume; TQL filter.

### 21.9 UI engineering

TanStack Query keys per endpoint; WS patches caches. URL = source of truth for selection (everything deep-linkable); Zustand for ephemeral only. Error boundaries per route; TLP error codes → human messages. Initial bundle <400 KB gz; Monaco + canvas code-split. **All trace content is hostile input**: escaped rendering, `rehype-sanitize`, no dangerouslySetInnerHTML — including AI-explain output.

## 22. CLI

```text
tracelens ui [--port 9090] [--db PATH] [--host 127.0.0.1] [--auth token] [--open] [--demo]
tracelens init                                # tracelens.toml + snippet
tracelens traces list|show|export|import|delete [TQL]
tracelens freeze <trace_id> [--redact standard] [--ttl 30d]
tracelens pull <trace_id>                     # freeze (if needed) + download ESB
tracelens sandbox run <esb> --entrypoint mod:fn [--live b] [--stub b] [--override k=v]
                     [--clock recorded] [--input-override f.json] [--strict-env] [--allow-net]
tracelens sandbox verify <esb> --entrypoint mod:fn
tracelens replay run <trace_id> [--override k=v] [--max-cost 5]     # trace-only simulator
tracelens diff <a> <b> [--json] ;  tracelens rca <id> [--question q] ;  tracelens explain <id> "…"
tracelens db prune|vacuum|migrate|path ;  tracelens doctor          # env/keys/adapters/server checks
tracelens login ;  tracelens push <trace_id>                        # cloud: device-code auth; share local trace
tracelens ci check --tql "…" [--since-tag pr-123]                   # exit 1 on match
```

typer + rich (terminal trace trees). All commands are HTTP clients of the server except `sandbox` (local) and `db`.

---