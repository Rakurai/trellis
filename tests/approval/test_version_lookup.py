"""Baseline approval reads a version by its commit identifier from the proposal ref, and finds the references the
studio's own store holds (slice #120, R2 and the reference finding). Real routes and real Git, with the substitute
engine as a separate process. No real render."""

import json
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from attempt_support import approve
from baseline_support import (
    PNG,
    BaselineProject,
    SubstituteEngine,
    open_studio,
    plumb,
)
from conftest import git
from proposal_support import VERSIONS, prompt_check, save_body, workflow_text


def attach(studio: TestClient, purpose: str, content: bytes, role: str = "structure") -> Response:
    return studio.post(
        "/api/project/references", data={"purpose": purpose, "role": role}, files={"file": ("pose.png", content)}
    )


def saved(studio: TestClient, body: dict[str, object]) -> dict[str, Any]:
    """The version a save returned, failing the test when the save was refused."""
    response = studio.post(VERSIONS, json=body)
    assert response.status_code == 200, response.text
    version: dict[str, Any] = response.json()["version"]
    return version


def saved_body(reference_id: str, workflow: str | None = None, seeds: tuple[int, ...] = (11,)) -> dict[str, object]:
    """A complete one-output request: the workflow's one image input is titled Structure."""
    return save_body(
        workflow if workflow is not None else workflow_text(),
        bindings=[(reference_id, "Structure")],
        checks=[prompt_check()],
        seeds=seeds,
        output_count=len(seeds),
    )


def test_a_version_saved_in_the_studio_is_approved_and_run_exactly_as_saved_with_the_reference_it_attached(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    text = workflow_text()
    with open_studio(baseline.path, engine) as studio:
        reference = attach(studio, "structure", PNG, role="palette").json()
        version = saved(studio, saved_body(reference["id"], text))

        shown = studio.get("/api/project/run-config").json()
        started = approve(studio, str(version["id"])).json()
        (launch,) = engine.await_launches(1)

    assert shown["version"] == version["id"]
    assert (shown["complete"], shown["problems"], shown["can_approve"]) == (True, [], True)
    assert started["run_config_version"] == version["id"]
    assert started["bindings"] == [{"slot": "Structure", "reference": reference["id"], "purpose": "structure"}]
    assert launch.workflow == text.encode()
    assert [binding["slot"] for binding in launch.bindings] == ["Structure"]
    assert [set(binding) for binding in launch.bindings] == [{"slot", "image", "purpose"}]
    assert "role" not in json.dumps([shown, version, started])
    assert (launch.target / launch.bindings[0]["image"]).read_bytes() == PNG
    assert git(baseline.path, "status", "--porcelain") == ""


def test_a_version_that_is_not_the_newest_on_the_proposal_ref_cannot_be_approved(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        reference = attach(studio, "structure", PNG).json()
        first = saved(studio, saved_body(reference["id"], seeds=(11,)))
        second = saved(studio, saved_body(reference["id"], seeds=(22,)))

        refused = approve(studio, str(first["id"]))
        shown = studio.get("/api/project/run-config").json()

    assert second["id"] != first["id"]
    assert shown["version"] == second["id"]
    assert refused.status_code == 409
    assert refused.json()["error"]["kind"] == "version_not_current"
    assert engine.launch_count() == 0


def test_a_commit_that_is_not_on_the_proposal_ref_cannot_be_approved_even_when_it_holds_a_run_config(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    tree = git(baseline.path, "rev-parse", f"{version}^{{tree}}")
    unreferenced = plumb(baseline.path, "commit-tree", tree, "-m", "Not on the proposal ref")
    git(baseline.path, "update-ref", "refs/heads/elsewhere", unreferenced)
    with open_studio(baseline.path, engine) as studio:
        refused = [approve(studio, candidate) for candidate in (unreferenced, version[:12])]
        shown = studio.get("/api/project/run-config").json()

    assert [response.status_code for response in refused] == [409, 409]
    assert {response.json()["error"]["kind"] for response in refused} == {"version_not_current"}
    assert shown["version"] == version
    assert engine.launch_count() == 0

