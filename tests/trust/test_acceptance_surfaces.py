"""A trusted value stays out of Main and out of everything the review and acceptance say (slice #182, R3), through real
routes and real Git, with the substitute engine as a separate process. No real render.

The values and the surfaces are those of `test_attempt_surfaces` (its markers, its `Surfaces` collector and its
`assert_trusted_values_absent` are reused): a marker in the engine's message text and notes, in the workflow's widget
values, properties and extra data, and in the attempt's recorded inputs (the reference's file name and bytes, and the
run config's constraint). The surfaces added here are every blob and message on `main`, and the responses of the
review, accept, revision, location and studio routes, each read with the marker in place.

By design `workflow.json` and `run-config.json` on `main` are the approved proposal version's own blobs, byte for byte
(`docs/architecture.md`, storage), so the workflow's widget values and the run config's constraint are in them as they
are in the proposal. The test requires those two blobs to equal the proposal's exactly and the marker to be in no other
blob, record or commit message on `main`.
"""

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from attempt_support import await_status
from baseline_support import (
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    as_retained_before_evaluator_kinds,
    open_studio,
)
from conftest import git
from main_support import (
    accept,
    acceptance,
    attempt_image,
    blob,
    commit_on_main,
)
from substitute_engine import fake_png
from trust_support import PREFIX, Surfaces, assert_trusted_values_absent, marked_project, taint

REVISIONS = "/api/project/main/revisions"
PROPOSAL_BLOBS = ("workflow.json", "run-config.json")


def planted_on_main(project: Path) -> list[tuple[str, str]]:
    """Every file of every commit on `main` and every commit message, as (label, text)."""
    found: list[tuple[str, str]] = []
    for commit in git(project, "rev-list", "refs/heads/main").splitlines():
        found.append((f"message of {commit[:8]}", git(project, "log", "-1", "--format=%B", commit)))
        for name in git(project, "ls-tree", "-r", "--name-only", commit).splitlines():
            found.append((f"{name} at {commit[:8]}", blob(project, commit, name).decode("latin-1")))
    return found


def assert_main_holds_no_trusted_value(project: Path, version: str | None) -> None:
    """The marker is in no blob on `main` but the approved proposal's own two, which equal the proposal's exactly."""
    for label, text in planted_on_main(project):
        if label.split(" at ")[0] in PROPOSAL_BLOBS:
            continue
        assert PREFIX not in text, f"{label} carries a trusted value"
    tip = git(project, "rev-parse", "refs/heads/main")
    if version is not None and "workflow.json" in git(project, "ls-tree", "--name-only", tip).splitlines():
        assert blob(project, tip, "workflow.json") == blob(project, version, "workflows/baseline.json")
        assert blob(project, tip, "run-config.json") == blob(project, version, "run-config.json")


def finish_marked(seen: Surfaces, engine: SubstituteEngine, version: str, project: Path) -> str:
    """Approve the marked proposal, let the engine finish with marked free text and return the attempt."""
    launched = engine.launch_count()
    attempt_id = str(seen.approve(version).json()["attempt_id"])
    launch = engine.await_launches(launched + 1)[-1]
    engine.release_render()
    await_status(launch.evaluation_dir, state="complete")
    taint(launch.evaluation_dir, "manifest.json", "status.json")
    seen.await_state(attempt_id, "complete")
    # The substitute reports only the placeholder scorer, whose result is never judged; acceptance needs a judged one.
    as_retained_before_evaluator_kinds(project, attempt_id)
    return attempt_id


@pytest.mark.parametrize("low_scores", [False, True], ids=["passing", "failing_checks_warned"])
def test_an_accepted_revision_and_every_answer_about_it_carry_no_trusted_value(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, low_scores: bool
) -> None:
    caplog.set_level(logging.DEBUG)
    if low_scores:
        # Scores that once made the result not qualified; the operator may now accept it beside a warning.
        engine.report(outputs=[{"scores": {"aesthetic": 0.1, "adherence": 0.1}}])
    version = marked_project(baseline)
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempt_id = finish_marked(seen, engine, version, baseline.path)
        seen.read_everything(attempt_id)
        review = seen.get(acceptance(attempt_id)).json()
        warned = {w["kind"] for w in review["evidence"]["warnings"]}
        assert ("check_failed" in warned) is low_scores
        assert review["offer"] == {"kind": "acceptable"}
        token = str(review["evidence"]["review_token"])
        first = seen.keep("POST accept", accept(studio, attempt_id, token))
        seen.keep("POST accept again", accept(studio, attempt_id, token))
        seen.get(f"{REVISIONS}/1")
        seen.get(f"{REVISIONS}/2")
        for location in (f"results/{attempt_id}", "main/revisions/1", "main/revisions/3"):
            seen.keep(f"PUT {location}", studio.put("/api/project/location", json={"location": location}))
        seen.get("/api/studio")
        seen.get("/api/project/run-config")

    assert first.status_code == 200
    marked = blob(baseline.path, version, "workflows/baseline.json").decode("latin-1")
    assert PREFIX in marked, "the workflow's widget values were not planted"
    assert_trusted_values_absent(seen, baseline.path, caplog.text, [attempt_id])
    assert_main_holds_no_trusted_value(baseline.path, version)


def drive(
    case: str, studio: TestClient, baseline: BaselineProject, engine: SubstituteEngine, seen: Surfaces
) -> list[str]:
    """Reach one refusal or failure with the markers in place. Returns the attempts it created."""
    if case == "not_found":
        seen.get(acceptance("no-such-attempt"))
        seen.keep("POST accept", accept(studio, "no-such-attempt", "token"))
        seen.get(f"{REVISIONS}/1")
        return []
    version = seen_version(baseline)
    if case == "running":
        attempt_id = str(seen.approve(version).json()["attempt_id"])
        engine.await_launches(1)
        seen.get(acceptance(attempt_id))
        seen.keep("POST accept", accept(studio, attempt_id, "token"))
        engine.release_render()
        seen.await_state(attempt_id, "complete")
        return [attempt_id]
    if case == "interrupted":
        attempt_id = str(seen.approve(version).json()["attempt_id"])
        (launch,) = engine.await_launches(1)
        engine.release_render()
        await_status(launch.evaluation_dir, state="running")
        taint(launch.evaluation_dir, "status.json")
        engine.release_exit()
        assert engine.await_exit(attempt_id) == 1
        seen.await_state(attempt_id, "interrupted")
        seen.get(acceptance(attempt_id))
        seen.keep("POST accept", accept(studio, attempt_id, "token"))
        return [attempt_id]

    attempt_id = finish_marked(seen, engine, version, baseline.path)
    token = str(seen.get(acceptance(attempt_id)).json()["evidence"]["review_token"])
    if case == "image_unavailable":
        attempt_image(baseline.path, attempt_id).unlink()
    elif case == "source_changed":
        attempt_image(baseline.path, attempt_id).write_bytes(fake_png(1234) + b"edited")
    elif case == "working_tree_conflict":
        (baseline.path / "workflow.json").write_text(f"{PREFIX} the operator's own file\n")
    elif case == "main_write_failed":
        (baseline.path / ".git" / "refs" / "heads" / "main.lock").write_text("")
    elif case == "main_changed":
        commit_on_main(baseline.path, "operator.txt", "the operator's own work\n")
    elif case == "main_has_revision":
        seen.keep("POST accept", accept(studio, attempt_id, token)).raise_for_status()
        engine.report()
        other = seen.approve(marked_project(baseline, budget={"seeds": [9], "output_count": 1})).json()["attempt_id"]
        engine.await_launches(2)
        seen.await_state(str(other), "complete")
        seen.get(acceptance(str(other)))
        seen.keep("POST accept", accept(studio, str(other), "token"))
        return [attempt_id, str(other)]
    seen.keep("POST accept", accept(studio, attempt_id, token))
    seen.get(acceptance(attempt_id))
    return [attempt_id]


def seen_version(baseline: BaselineProject) -> str:
    return git(baseline.path, "rev-parse", "refs/trellis/proposal/integration")


CASES = [
    "not_found",
    "running",
    "interrupted",
    "image_unavailable",
    "source_changed",
    "working_tree_conflict",
    "main_write_failed",
    "main_changed",
    "main_has_revision",
]


@pytest.mark.parametrize("case", CASES)
def test_a_refusal_or_failure_with_the_values_in_place_says_none_of_them(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    changes: dict[str, object] = {}
    if case == "interrupted":
        allow_outputs(2, monkeypatch, engine)
        engine.report(ending="crash")
        changes = {"budget": {"seeds": [11, 22], "output_count": 2}}
    version = marked_project(baseline, **changes)
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempts = drive(case, studio, baseline, engine, seen)

    refused = [label for label, _ in seen.responses if "-> 4" in label or "-> 5" in label]
    assert refused, f"{case} reached no refusal or failure"
    assert_trusted_values_absent(seen, baseline.path, caplog.text, attempts)
    assert_main_holds_no_trusted_value(baseline.path, version)
