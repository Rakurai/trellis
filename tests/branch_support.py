"""Helpers for tests of branches: cards made by the fake `clo`, branch routes, and conversations written by hand."""

import json
from pathlib import Path
from typing import Any

import httpx

from clo_support import optimize
from conftest import git
from thread_support import state_root

MESSAGE = '{{"kind":"operator_message","id":"{id}","text":"{text}","sent_at":"{at}"}}\n'
STARTED = '{{"kind":"reply_started","reply_id":"r{id}","message_id":"{id}","started_at":"{at}"}}\n'
COMPLETED = '{{"kind":"reply_completed","reply_id":"r{id}"}}\n'


def card_with_workflow(project: Path, branch: str, text: str, instruction: str = "") -> str:
    """One card on `branch` whose tree holds `workflow.json` with `text`, and its sha. Without an instruction the
    commit has none, and the card's title is the fallback from its commit."""
    file = project.parent / "workflow-input.json"
    file.write_text(text)
    given = ["--instruction", instruction] if instruction else []
    optimize(project, branch, *given, "--file", f"workflow.json={file}")
    return git(project, "rev-parse", branch)


def exchange(identifier: str, text: str, at: str) -> str:
    """The turn-log records of one operator message and its finished reply."""
    return (
        MESSAGE.format(id=identifier, text=text, at=at)
        + STARTED.format(id=identifier, at=at)
        + COMPLETED.format(id=identifier)
    )


def write_log(project: Path, thread_id: str, log: str, branch: str = "main") -> None:
    """A thread record and turn log as an earlier session left them, before the studio opens the project."""
    directory = state_root(project) / "threads" / thread_id
    directory.mkdir(parents=True)
    record = {"format": 1, "thread_id": thread_id, "branch": branch, "session_id": "s", "session_established": True}
    (directory / "thread.json").write_text(json.dumps(record))
    (directory / "turns.jsonl").write_text(log)


def integration_branch(project: Path, name: str, source: str, title: str = "Render the workflow unchanged.") -> None:
    """An integration branch as the earlier studio made it, for Approve to act on: a branch at Main's tip in the fake's
    own repository and a thread record that says which card it brings in. No route makes one any more."""
    git(project, "branch", name, "main")
    directory = state_root(project) / "threads" / f"thread-{name}"
    directory.mkdir(parents=True)
    record = {"format": 1, "thread_id": directory.name, "branch": name, "session_id": "s", "session_established": False}
    (directory / "thread.json").write_text(json.dumps({**record, "integrates": {"sha": source, "title": title}}))


def create_branch(http: httpx.Client, name: str, source: str, **fields: object) -> httpx.Response:
    return http.post("/api/project/branches", json={"name": name, "from": source, **fields})


def branch_named(http: httpx.Client, name: str) -> dict[str, Any]:
    listed: list[dict[str, Any]] = http.get("/api/project/branches").json()["branches"]
    return next(branch for branch in listed if branch["name"] == name)


def thread_directories(project: Path) -> list[str]:
    return sorted(path.name for path in (state_root(project) / "threads").iterdir())
