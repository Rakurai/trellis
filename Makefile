# Convenience targets. CI and docs/agents/workflow.md name the underlying commands, so Make is optional.
.PHONY: setup check-fast e2e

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

e2e:
	npm --prefix web run test:e2e
