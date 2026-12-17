"""Helpers shared by the thread and reference tests."""

from pathlib import Path

import httpx

from conftest import git

THREAD = "/api/project/conversations/integration"
PNG = b"\x89PNG\r\n\x1a\n" + b"not-a-real-image-but-a-png-signature"


def state_root(project: Path) -> Path:
    return project / ".git" / "trellis-studio"


def thread(studio: httpx.Client) -> dict[str, object]:
    response = studio.get(THREAD)
    response.raise_for_status()
    body: dict[str, object] = response.json()
    return body


def entries(studio: httpx.Client) -> list[dict[str, object]]:
    found = thread(studio)["entries"]
    assert isinstance(found, list)
    return found


def send(studio: httpx.Client, text: str) -> httpx.Response:
    return studio.post(f"{THREAD}/messages", json={"text": text})


def stop(studio: httpx.Client, reply_id: object) -> httpx.Response:
    return studio.post(f"{THREAD}/replies/{reply_id}/stop")


def attach(
    studio: httpx.Client, purpose: str, content: bytes = PNG, filename: str = "pose.png", role: str | None = "structure"
) -> httpx.Response:
    """Attach a reference through the route. A `role` of None leaves the field out of the form."""
    form = {"purpose": purpose} if role is None else {"purpose": purpose, "role": role}
    return studio.post("/api/project/references", data=form, files={"file": (filename, content)})


def set_role(studio: httpx.Client, reference_id: str, role: str | None) -> httpx.Response:
    """Change a reference's role through the operator's route. A `role` of None sends a body without the field."""
    body = {} if role is None else {"role": role}
    return studio.put(f"/api/project/references/{reference_id}/role", json=body)


def references(studio: httpx.Client) -> list[dict[str, object]]:
    response = studio.get("/api/project/references")
    response.raise_for_status()
    found = response.json()["references"]
    assert isinstance(found, list)
    return found


def repository_state(project: Path) -> tuple[str, str, str]:
    """Head, tracked files and working-tree status: what a render or a Main change would alter."""
    head, files = git(project, "rev-parse", "HEAD"), git(project, "ls-tree", "-r", "HEAD")
    return head, files, git(project, "status", "--porcelain")
