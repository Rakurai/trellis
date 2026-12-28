"""Helpers for tests of branches: cards made by the fake `clo`, and branch views."""

from pathlib import Path
from typing import Any

import httpx

from clo_support import optimize
from conftest import git


def card_with_workflow(project: Path, branch: str, text: str, instruction: str = "") -> str:
    """One card on `branch` whose tree holds `workflow.json` with `text`, and its sha. Without an instruction the
    commit has none, and the card's title is the fallback from its commit."""
    file = project.parent / "workflow-input.json"
    file.write_text(text)
    given = ["--instruction", instruction] if instruction else []
    optimize(project, branch, *given, "--file", f"workflow.json={file}")
    return git(project, "rev-parse", branch)


def branch_named(http: httpx.Client, name: str) -> dict[str, Any]:
    listed: list[dict[str, Any]] = http.get("/api/project/branches").json()["branches"]
    return next(branch for branch in listed if branch["name"] == name)
