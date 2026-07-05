# TraceLens UI (S1.5)

This is the local Timeline UI: React 18 + TypeScript + Vite, built into
`../packages/tracelens-server/src/tracelens_server/static/` so `tracelens ui`
serves the browser app and API on one local port.

Core files:
- `src/theme/tokens.css` — normative design tokens (SPEC_6 §21.1)
- `src/lib/api-types.ts` — `/api/v2` and proto3-JSON contract
- `src/lib/trace-model.ts` + `src/lib/view.ts` — immutable timeline model and viewport math
- `src/components/Timeline.contract.md` — canvas timeline implementation contract

Commands:

```bash
npm install
npm run dev      # Vite dev server, proxies API/WS to :9090
npm run build    # writes the FastAPI-served static bundle
npm test
npm run test:e2e # expects the scripts/ui_e2e.py harness env
```

Repo-level shortcuts:

```bash
make ui
make ui-core-test
make ui-e2e      # starts real FastAPI server, seeds record_demo, runs Playwright
make ui-check
```

Reading list: SPEC_6 §21 + SPEC_4 §14. Exit criteria live in `docs/MILESTONE.md`.
