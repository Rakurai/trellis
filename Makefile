# Convenience targets. CI and docs/agents/workflow.md name the underlying commands, so Make is optional.
.PHONY: setup check-fast check-full e2e studio-demo

setup:
	uv sync
	npm --prefix web ci
	git config core.hooksPath .githooks

check-fast:
	uv run ruff check
	uv run mypy
	uv run python scripts/check_test_imports.py
	npm --prefix web run typecheck
	npm --prefix web run lint
	npm --prefix web run check:api

check-full:
	uv run pytest
	npm --prefix web test

e2e:
	npm --prefix web run test:e2e

# A browser-only demo of Studio on loopback. STUDIO_DEMO_PORT picks the port; the server prints the address to open.
# exec hands the process to npm, so a terminate signal from make or the terminal reaches the server and stops it cleanly.
studio-demo:
	exec npm --prefix web run demo
