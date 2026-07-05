.PHONY: check lint test codegen codegen-check verify-gate ui ui-build ui-build-check ui-core-test ui-e2e ui-check ui-dev
check: lint codegen-check test
lint:
	uv run ruff check packages scripts
	uv run ruff format --check packages scripts
test:
	uv run pytest -q
codegen:
	uv run python scripts/codegen.py
codegen-check:
	uv run python scripts/codegen.py --check
verify-gate:   # replay verification on golden bundles — NEVER waive (CLAUDE.md rule 7)
	uv run pytest -q -m verify_gate --no-skip-verify 2>/dev/null || uv run pytest -q -m verify_gate

golden:
	uv run python scripts/golden.py

golden-check:
	uv run python scripts/golden.py --check

ui: ui-build

ui-build:
	npm --prefix ui run build

ui-build-check:
	npm --prefix ui run build
	git diff --exit-code -- packages/tracelens-server/src/tracelens_server/static

ui-core-test:
	npm --prefix ui test

ui-e2e: ui-build
	uv run python scripts/ui_e2e.py

# UI changes should run this explicit gate; `check` stays the core Python/proto gate.
ui-check: ui-build-check ui-core-test ui-e2e

ui-dev:
	npm --prefix ui run dev
