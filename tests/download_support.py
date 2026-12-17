"""Shared setup for the retained image download tests (slice #266, R1 to R3).

Wire contract the tests state, the way the operator's browser and a direct request meet it:

- `GET /api/project/attempts/{id}/downloads` lists what the operator may save, one entry per result slot in the result's
  order: `{"slots": [{"slot_id", "download"}]}`. `download` is `{"kind": "available", "url", "filename"}` or
  `{"kind": "unavailable"}`. An attempt with no retained result has no entries. The attempt view and the image route
  are unchanged.
- `GET /api/project/attempts/{id}/outputs/{slot}/download`, with the `sha256` query the listed url carries or none,
  answers 200 with the retained PNG bytes as an attachment; 404 `output_not_found` when the attempt has no such output
  with a retained file; 409 `output_changed` when `sha256` no longer matches the bytes; 422
  `output_not_downloadable` when the retained file is not a clean PNG, or does not match the digest its record kept.
- A retained output's record kept the SHA-256 of its copied bytes as `sha256` when the attempt finished. A record
  written before that has none, and its file is judged by its own bytes alone.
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


def downloads(studio: TestClient, attempt_id: str) -> dict[str, dict[str, Any]]:
    """The listed download of each slot, by slot id."""
    response = studio.get(f"{ATTEMPT}/{attempt_id}/downloads")
    assert response.status_code == 200
    return {entry["slot_id"]: entry["download"] for entry in response.json()["slots"]}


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
