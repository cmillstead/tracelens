# TraceLens UI (S1.5)

Judgment-dense groundwork is committed here (do not reinvent):
- src/theme/tokens.css     — normative design tokens (SPEC_6 §21.1)
- src/lib/api-types.ts     — API/event contract for the UI
- src/components/Timeline.contract.md — canvas timeline implementation contract

Mechanical scaffold is deliberately NOT committed (do it in Claude Code, S1.5 step 1):
  npm create vite@latest . -- --template react-ts
  npm i @tanstack/react-query @tanstack/react-router @tanstack/react-virtual zustand
  npm i -D tailwindcss playwright vitest @vitest/ui
Then: wire tokens.css into the Tailwind config as CSS-var-backed colors; build
output goes to ../packages/tracelens-server/src/tracelens_server/static/ (uvicorn
serves it at / when present — see app.py mount); add `make ui` + CI job.
Reading list: SPEC_6 §21 + SPEC_4 §14. Exit criteria in docs/MILESTONE.md.
