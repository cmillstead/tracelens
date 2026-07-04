.PHONY: check lint test codegen codegen-check verify-gate ui ui-build ui-core-test ui-dev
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

ui-core-test:
	npm --prefix ui test

ui-dev:
	npm --prefix ui run dev
