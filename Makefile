.PHONY: setup check-fast build

setup:
	uv sync
	npm --prefix web ci

check-fast:
	.venv/bin/ruff check
	.venv/bin/mypy
	.venv/bin/python scripts/check_test_imports.py
	npm --prefix web run typecheck
	npm --prefix web run lint
	npm --prefix web run check:api

build:
	npm --prefix web run build
