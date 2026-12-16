"""Routes and helpers shared by the tests that approve, run and read attempts through the real studio with the
substitute engine."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    wait_until,
)

APPROVALS = "/api/project/approvals"


def approve(studio: TestClient, version: str) -> Response:
    return studio.post(APPROVALS, json={"version": version, "confirmed_real_render": True})


def attempt_state(studio: TestClient, attempt_id: str) -> str:
    return str(studio.get(f"/api/project/attempts/{attempt_id}").json()["state"])


def await_complete(studio: TestClient, attempt_id: str) -> dict[str, Any]:
    wait_until(lambda: attempt_state(studio, attempt_id) == "complete", "the attempt to complete")
    body: dict[str, Any] = studio.get(f"/api/project/attempts/{attempt_id}").json()
    return body


ATTEMPT = "/api/project/attempts"


RUN_CONFIG = "/api/project/run-config"


def view(studio: TestClient, attempt_id: str) -> dict[str, Any]:
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()
    return body


def await_state(studio: TestClient, attempt_id: str, state: str) -> dict[str, Any]:
    wait_until(lambda: view(studio, attempt_id)["state"] == state, f"the attempt to be {state}")
    return view(studio, attempt_id)


def await_status(run_dir: Path, **fields: object) -> None:
    def written() -> bool:
        try:
            status = json.loads((run_dir / "status.json").read_text())
        except (FileNotFoundError, ValueError):
            return False
        return all(status.get(key) == value for key, value in fields.items())

    wait_until(written, f"the engine's status {fields}")


def started_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> tuple[str, Path, str]:
    """Approve, and return the attempt id, the engine's evaluation directory for the run and its run id once it
    reports running."""
    attempt_id = approve(studio, version).json()["attempt_id"]
    wait_until(
        lambda: engine.launch_count() > 0 and any(i.run_id == attempt_id for i in engine.invocations()),
        "the attempt's engine launch",
    )
    run_dir = next(i.evaluation_dir for i in engine.invocations() if i.run_id == attempt_id)
    await_status(run_dir, state="running")
    return attempt_id, run_dir, attempt_id


def record_of(baseline: BaselineProject, attempt_id: str) -> Path:
    return baseline.path / ".git" / "trellis-studio" / "attempts" / attempt_id / "attempt.json"


def run_again(studio: TestClient, attempt_id: str) -> Response:
    return studio.post(f"/api/project/attempts/{attempt_id}/run-again", json={"confirmed_real_render": True})


def error_kind(response: Response) -> str:
    return str(response.json()["error"]["kind"])


def fail_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> str:
    """Approve and let the engine end without usable output; the attempt is complete and failed."""
    engine.report(ending="failed")
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(1)
    engine.release_render()
    await_complete(studio, attempt_id)
    return attempt_id


def check(
    id_: str, measure: str, threshold: dict[str, object], *, kind: str = "required", scope: str = "per_output"
) -> dict[str, object]:
    label = id_.capitalize()
    kind = "optional_target" if kind == "optional" else kind
    evidence = "detection" if threshold["kind"] == "detection" else "axis_score"
    return {
        "id": id_,
        "label": label,
        "kind": kind,
        "scope": scope,
        "measure": measure,
        "threshold": threshold,
        "evidence": evidence,
    }


def config_with(*checks: dict[str, object]) -> dict[str, object]:
    return complete_run_config(evaluation={"version": EVALUATION_VERSION, "checks": list(checks)})


def engine_text_anywhere_trellis_wrote(project: Path, attempt_id: str) -> list[str]:
    """Everything Trellis wrote for the attempt, outside what it gave the engine (the approved workflow and the import
    target, with its copied references) and what the engine wrote (the run directory)."""
    root = project / ".git" / "trellis-studio" / "attempts" / attempt_id
    engine_side = {"run", "target", "workflow.json"}
    return [
        path.read_bytes().decode("latin-1")
        for path in root.rglob("*")
        if path.is_file() and path.relative_to(root).parts[0] not in engine_side
    ]
