"""Shared setup for saving one original retained Studio image.

The wire contract the tests state, as the operator's browser and a direct request meet it:

- An attempt view's `available` image carries `download`: `{"url", "sha256", "filename"}`. `sha256` is the digest of the
  bytes the retained read just measured, `url` is the download route with that digest as its `sha256` query, and
  `filename` is a Studio-generated `.png` name made of safe characters. An `unavailable` image carries no download.
- `GET /api/project/attempts/{id}/outputs/{slot}/download`, with the `sha256` query or without it, answers 200 with the
  retained bytes unchanged, as `image/png`, `Content-Disposition: attachment` naming the listed filename and
  `Cache-Control: no-store`. It answers 404 `attempt_not_found` or `output_not_found` when the attempt, the slot or the
  retained file is missing, replaced, or has no recorded digest. It answers 409 `output_changed` only when the file is
  valid and the `sha256` query is not the digest measured now.
"""

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from attempt_support import ATTEMPT, approve
from baseline_support import SubstituteEngine, wait_until

SAFE_FILENAME = re.compile(r"[A-Za-z0-9._-]+\.png")


def available_image(attempt_id: str, slot_id: str, content: bytes) -> dict[str, Any]:
    """The `image` the attempt view states for a slot whose retained bytes are `content`."""
    digest = hashlib.sha256(content).hexdigest()
    route = f"{ATTEMPT}/{attempt_id}/outputs/{slot_id}"
    return {
        "kind": "available",
        "url": f"{route}/image",
        "download": {
            "url": f"{route}/download?sha256={digest}",
            "sha256": digest,
            "filename": f"trellis-{attempt_id}-{slot_id}.png",
        },
    }


def attempt_directory(project: Path, attempt_id: str) -> Path:
    return project / ".git" / "trellis-studio" / "attempts" / attempt_id


def retained_file(project: Path, attempt_id: str, slot_id: str) -> Path:
    return attempt_directory(project, attempt_id) / "outputs" / f"{slot_id}.png"


def finish_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> str:
    """Approve the version, let the substitute engine render and wait for the retained result."""
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(1)
    engine.release_render()
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
    return attempt_id


def slot_images(studio: TestClient, attempt_id: str) -> dict[str, dict[str, Any]]:
    """The `image` of each slot that has one, by slot id, as the attempt view states it."""
    response = studio.get(f"{ATTEMPT}/{attempt_id}")
    assert response.status_code == 200
    return {slot["slot_id"]: slot["image"] for slot in response.json()["result"]["slots"] if "image" in slot}


def as_archived_without_digests(project: Path, attempt_id: str) -> None:
    """Rewrite a finished attempt's record as one written before output digests were kept."""
    record = attempt_directory(project, attempt_id) / "attempt.json"
    body = json.loads(record.read_text())
    for output in body["result"]["outputs"]:
        output.pop("sha256", None)
    record.write_text(json.dumps(body))


def tree_state(root: Path) -> dict[str, tuple[int, int, str]]:
    """Every file under `root`, including the Git directory, as size, modification time and digest."""
    state: dict[str, tuple[int, int, str]] = {}
    for directory, _, names in os.walk(root):
        for name in names:
            path = Path(directory) / name
            if not path.exists():
                continue
            stat = path.stat()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            state[str(path.relative_to(root))] = (stat.st_size, stat.st_mtime_ns, digest)
    return state
