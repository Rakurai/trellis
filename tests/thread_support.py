"""Helpers shared by the thread, card and agent tests: the routes of one branch, spoken over HTTP."""

from pathlib import Path

import httpx

from conftest import git

PNG = b"\x89PNG\r\n\x1a\n" + b"not-a-real-image-but-a-png-signature"


def branch_path(branch: str = "main") -> str:
    return f"/api/project/branches/{branch}"


def state_root(project: Path) -> Path:
    return project / ".git" / "trellis-studio"


def thread(studio: httpx.Client, branch: str = "main") -> dict[str, object]:
    response = studio.get(f"{branch_path(branch)}/thread")
    response.raise_for_status()
    body: dict[str, object] = response.json()
    return body


def entries(studio: httpx.Client, branch: str = "main") -> list[dict[str, object]]:
    found = thread(studio, branch)["entries"]
    assert isinstance(found, list)
    return found


def send(studio: httpx.Client, text: str, branch: str = "main", attachments: list[str] | None = None) -> httpx.Response:
    return studio.post(f"{branch_path(branch)}/thread/messages", json={"text": text, "attachments": attachments or []})


def stop(studio: httpx.Client, reply_id: object, branch: str = "main") -> httpx.Response:
    return studio.post(f"{branch_path(branch)}/thread/replies/{reply_id}/stop")


def attach(
    studio: httpx.Client, content: bytes = PNG, filename: str = "pose.png", branch: str = "main"
) -> httpx.Response:
    """Upload a file through the route."""
    return studio.post(f"{branch_path(branch)}/attachments", files={"file": (filename, content)})


def repository_state(project: Path) -> tuple[str, str, str]:
    """Head, tracked files and working-tree status: what a run or a store write would alter."""
    head, files = git(project, "rev-parse", "HEAD"), git(project, "ls-tree", "-r", "HEAD")
    return head, files, git(project, "status", "--porcelain")
