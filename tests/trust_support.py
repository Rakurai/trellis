"""Markers planted in every untrusted input, and the surfaces a flow lets the studio say, for the trusted-content
tests."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from attempt_support import ATTEMPT, RUN_CONFIG, approve, engine_text_anywhere_trellis_wrote, run_again
from baseline_support import PNG, REFERENCE, SLOT, BaselineProject, complete_run_config, wait_until
from run_config_support import workflow_document

PREFIX = "TRUSTED-MARKER"


def marker(surface: str) -> str:
    return f"{PREFIX}-{surface}-4e1c"


def marked_workflow() -> bytes:
    document: dict[str, Any] = workflow_document()
    document["nodes"][0]["title"] = SLOT
    document["nodes"][1]["widgets_values"] = [marker("workflow-widget")]
    document["nodes"][1]["properties"] = {"note": marker("workflow-property")}
    document["extra"] = {"note": marker("workflow-extra")}
    return json.dumps(document).encode()


def marked_project(baseline: BaselineProject, **changes: object) -> str:
    """The project's reference, workflow and run config carry markers; the committed version is returned."""
    folder = baseline.path / ".git" / "trellis-studio" / "references" / REFERENCE
    (folder / "media").write_bytes(PNG + marker("reference-bytes").encode())
    stored = json.loads((folder / "reference.json").read_text())
    stored["reference"]["filename"] = f"{marker('reference-filename')}.png"
    (folder / "reference.json").write_text(json.dumps(stored))
    config = complete_run_config(constraints=[marker("run-config-constraint")], **changes)
    return baseline.commit(config, marked_workflow())


class Surfaces:
    """Everything a flow lets the studio say, collected as it happens."""

    def __init__(self, studio: TestClient) -> None:
        self.studio = studio
        self.responses: list[tuple[str, str]] = []

    def keep(self, label: str, response: Response) -> Response:
        text = response.content.decode("latin-1") + str(dict(response.headers))
        self.responses.append((f"{label} -> {response.status_code}", text))
        return response

    def get(self, path: str) -> Response:
        return self.keep(f"GET {path}", self.studio.get(path))

    def approve(self, version: str) -> Response:
        return self.keep("POST approvals", approve(self.studio, version))

    def run_again(self, attempt_id: str) -> Response:
        return self.keep("POST run-again", run_again(self.studio, attempt_id))

    def read_everything(self, attempt_id: str, slots: int = 1) -> None:
        self.get(RUN_CONFIG)
        self.get(f"{ATTEMPT}/{attempt_id}")
        for number in range(1, slots + 1):
            self.get(f"{ATTEMPT}/{attempt_id}/outputs/output-{number}/image")

    def await_state(self, attempt_id: str, state: str) -> dict[str, Any]:
        def reached() -> bool:
            return bool(self.get(f"{ATTEMPT}/{attempt_id}").json().get("state") == state)

        wait_until(reached, f"the attempt to be {state}")
        body: dict[str, Any] = self.get(f"{ATTEMPT}/{attempt_id}").json()
        return body


def assert_trusted_values_absent(
    surfaces: Surfaces, project: Path, log: str, attempts: list[str]
) -> None:
    """No marker in any response or log line, and none but the stored evidence in anything Trellis wrote."""
    assert surfaces.responses, "the flow read nothing"
    for label, text in surfaces.responses:
        assert PREFIX not in text, f"{label} carries a trusted value"
    assert PREFIX not in log, "a log line carries a trusted value"
    for attempt_id in attempts:
        for text in engine_text_anywhere_trellis_wrote(project, attempt_id):
            assert PREFIX not in text, "an attempt record carries a trusted value"


def taint(evaluation_dir: Path, *files: str) -> None:
    """Add free text to the engine's own files, as an engine with a chatty failure would write it."""
    for name in files:
        path = evaluation_dir / name
        report = json.loads(path.read_text())
        kind = name.split(".")[0]
        report["note"] = marker(f"engine-{kind}-note")
        report["message"] = marker(f"engine-{kind}")
        if report.get("failure"):
            report["failure"]["message"] = marker(f"engine-{kind}-failure")
        report["prose"] = {"failure": marker(f"engine-{kind}-prose")}
        for replica in report.get("replicas", []):
            for output in replica["outputs"]:
                output["message"] = marker(f"engine-{kind}-output")
                output["note"] = marker(f"engine-{kind}-output-note")
        path.write_text(json.dumps(report))
