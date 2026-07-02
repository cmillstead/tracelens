# Timeline canvas component — implementation contract (SPEC_6 §21.4)

The ONE component worth getting right first. Whoever implements it, honor:

## Data model (build once per trace, immutable)
- Input: TlpEvent[] (lamport-ordered from the API — NEVER re-sort by wallTime).
- Pair START/END by spanId -> Span {spanId, parent, class, t0, t1, depth, actor}.
  POINT events attach to their parent span row as diamond markers.
- Unterminated spans (START without END on a finalized trace): render open-ended
  with a fade + flag; they feed the R-UNTERMINATED RCA rule, so make them visible.
- Precompute: depth via parent chain; row index = DFS order; per-actor lane tint.
- Interval index for hit-testing: rows are y-bands; within a row, spans sorted by
  t0 -> binary search on x. No O(n) scans in mousemove.

## Rendering rules
- Single <canvas>, devicePixelRatio-scaled; redraw on pan/zoom via rAF; cull to
  viewport (both axes). Target: 60fps at 10k spans, first paint <500ms.
- X = time (zoomable, wheel/pinch, anchor under cursor), Y = rows (24px each).
- Bar fill = var(--span-<class>) from tokens.css (read via getComputedStyle once
  per theme change, cache the resolved colors — canvas can't use CSS vars live).
- servedFromLedger=true -> hatched pattern (createPattern, cache it).
- error edge -> 2px var(--failure) left border. Selected span -> accent outline.
- Minimap strip (fixed 40px, whole trace) with viewport window drag.

## Interaction contract
- Click -> select span -> URL ?span= updates (URL is the source of truth;
  selection state flows DOWN from the router, not up from the canvas).
- Hover -> tooltip (name, class, duration, cost) — DOM overlay, not canvas text.
- Keyboard: j/k moves selection in row order; enter expands in SpanTree (the
  tree, inspector, and canvas all observe the same ?span= param).

## Do NOT
- Do not sort by timestamp anywhere (CLAUDE.md rule 3).
- Do not render payload content on canvas (hostile input goes through the
  sanitized DOM inspector only — CLAUDE.md rule 9).
- Do not use a charting library (SPEC_1 stack table: custom renderer).
