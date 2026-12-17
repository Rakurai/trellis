"""The operator may accept a valid baseline whose checks failed, are unverified or whose image is gone (slice #256, S6.1
to S6.3), through real routes and real Git, with the substitute engine shaped to report real scores. No real render.

Contract added to `main_support`'s wire: the review's `evidence.warnings` lists `{kind, message, check_id, label,
slot_id, cause}` with `kind` one of `check_failed`, `check_unverified` (a required check, `cause` `failed` or
`missing_evidence`) and `image_unavailable` (a present slot whose retained image is gone; check fields null). A warning
never changes `offer`, which stays `acceptable`. A new refusal `workflow_unavailable` (with a `message`) applies when
the approved version's workflow cannot be read: the review still answers 200 with its verdicts and slots, and
`evidence.workflow` is null. The Main files keep their documented shape; a slot whose image is gone is recorded with
`image: null`, never with a digest.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from attempt_support import check, config_with
from baseline_support import BaselineProject, SubstituteEngine, complete_run_config, open_studio
from conftest import git
from main_support import (
    EVIDENCE_RECORD,
    accept,
    attempt_image,
    blob,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    review_of,
    revision_commits,
    sha256,
    together,
    tree_names,
)
from qualification_support import at_least
from substitute_engine import fake_png

REVISIONS = "/api/project/main/revisions"
ABSENT: dict[str, object] = {"kind": "detection", "holds_when": "absent"}
FAILED = ("failed", config_with(check("floor", "aesthetic", at_least(0.9))))
UNVERIFIED = ("unverified", config_with(check("clean", "watermark", ABSENT)))
WARNED = [
    pytest.param(FAILED[1], "failed", id="failed check"),
    pytest.param(UNVERIFIED[1], "unverified", id="unverified check"),
]


def token_of(review: dict[str, Any]) -> str:
    assert review["offer"] == {"kind": "acceptable"}, review["offer"]
    return str(review["evidence"]["review_token"])


def drop_stored_workflow(project: Path, version: str) -> None:
    """Make the approved version's workflow unreadable by removing its Git object, as a damaged repository would."""
    stored = git(project, "rev-parse", f"{version}:workflows/baseline.json")
    path = project / ".git" / "objects" / stored[:2] / stored[2:]
    assert path.is_file(), "the disposable repository keeps this blob as a loose object"
    path.unlink()


@pytest.mark.parametrize(("config", "verdict"), WARNED)
def test_accepting_a_warned_result_publishes_its_evidence_exactly_as_retained(
    baseline: BaselineProject, engine: SubstituteEngine, config: dict[str, object], verdict: str
) -> None:
    # The substitute engine, like the real adapter, scores one goal axis per check measure, so each case keeps its own.
    scores = {"failed": {"aesthetic": 0.8125}, "unverified": {"watermark": 0.0}}[verdict]
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine, config)
        review = review_of(studio, attempt_id).json()
        token = token_of(review)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 200
        revision = response.json()
        assert studio.get(f"{REVISIONS}/1").json() == revision
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    evidence = json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))
    assert [v["verdict"] for v in evidence["verdicts"]] == [verdict]
    assert evidence["verdicts"] == review["evidence"]["verdicts"] == revision["verdicts"]
    assert evidence["outputs"][0]["scores"] == review["evidence"]["slots"][0]["scores"] == scores
    assert evidence["outputs"][0]["image"]["sha256"] == sha256(fake_png(1234))
    assert set(evidence) == {"format", "evaluation_version", "verdicts", "outputs", "aggregates"}
    assert blob(baseline.path, tip, "run-config.json") == blob(baseline.path, version, "run-config.json")
    assert tree_names(baseline.path, tip) == sorted(
        ["trellis-project.json", "workflow.json", "run-config.json", "main-revision.json", EVIDENCE_RECORD]
    )
    assert [slot["image"]["kind"] for slot in revision["outputs"]] == ["available"]
    assert git(baseline.path, "status", "--porcelain") == ""
    assert engine.launch_count() == 1


def test_a_result_whose_image_was_already_gone_is_accepted_without_claiming_an_image(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        attempt_image(baseline.path, attempt_id).unlink()
        review = review_of(studio, attempt_id).json()

        response = accept(studio, attempt_id, token_of(review))

        assert response.status_code == 200
        revision = response.json()
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    (output,) = json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))["outputs"]
    assert output["image"] is None and output["scores"] == {"aesthetic": 0.8125} and output["status"] == "scored"
    (slot,) = revision["outputs"]
    assert slot["image"] == {"kind": "unavailable"} and slot["scores"] == {"aesthetic": 0.8125}
    assert revision["verdicts"] == review["evidence"]["verdicts"]
    assert revision["workflow"] == review["evidence"]["workflow"]
    assert len(revision_commits(baseline.path)) == 1


def test_an_image_that_comes_back_after_the_warning_makes_the_review_stale_and_a_fresh_review_shows_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        image = attempt_image(baseline.path, attempt_id)
        image.unlink()
        token = token_of(review_of(studio, attempt_id).json())
        image.write_bytes(fake_png(1234))
        before = capture(baseline.path)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 409
        assert error_of(response)[0] == "acceptance_source_changed"
        assert capture(baseline.path) == before
        fresh = review_of(studio, attempt_id).json()
        assert fresh["evidence"]["warnings"] == []
        assert accept(studio, attempt_id, token_of(fresh)).status_code == 200
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert json.loads(blob(baseline.path, tip, EVIDENCE_RECORD))["outputs"][0]["image"]["sha256"] == sha256(
        fake_png(1234)
    )


def test_a_result_whose_approved_workflow_is_missing_cannot_be_applied_and_keeps_its_evidence_visible(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine, FAILED[1])
        drop_stored_workflow(baseline.path, version)
        attempt_image(baseline.path, attempt_id).unlink()
        before = capture(baseline.path)

        response = review_of(studio, attempt_id)

        assert response.status_code == 200
        review = response.json()
        assert review["offer"]["kind"] == "refused"
        (refusal,) = review["offer"]["refusals"]
        assert refusal["kind"] == "workflow_unavailable"
        assert "workflow" in refusal["message"].lower() and refusal["message"].endswith(".")
        evidence = review["evidence"]
        assert evidence["workflow"] is None
        assert [v["verdict"] for v in evidence["verdicts"]] == ["failed"]
        assert evidence["slots"][0]["scores"] == {"aesthetic": 0.8125}
        assert [w["kind"] for w in evidence["warnings"]] == ["check_failed", "image_unavailable"]

        refused = accept(studio, attempt_id, str(evidence["review_token"]))

        assert refused.status_code == 409
        kind, message = error_of(refused)
        assert kind == "acceptance_refused" and "workflow" in message.lower()
        assert capture(baseline.path) == before
    assert revision_commits(baseline.path) == []


def test_the_engines_disposable_files_are_not_the_approved_workflow(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, UNVERIFIED[1])
        (launch,) = engine.invocations()
        for leftover in sorted(launch.run_dir.rglob("*"), reverse=True):
            leftover.unlink() if leftover.is_file() else leftover.rmdir()
        launch.run_dir.rmdir()

        review = review_of(studio, attempt_id).json()

        assert review["offer"] == {"kind": "acceptable"}
        assert [node["type"] for node in review["evidence"]["workflow"]["nodes"]] == ["LoadImage", "SaveImage"]
        assert accept(studio, attempt_id, token_of(review)).status_code == 200


@pytest.mark.parametrize(("config", "verdict"), WARNED)
def test_a_warned_result_keeps_the_stale_base_working_file_retry_and_one_revision_safeguards(
    baseline: BaselineProject, engine: SubstituteEngine, config: dict[str, object], verdict: str
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, config)
        token = token_of(review_of(studio, attempt_id).json())

        moved = commit_on_main(baseline.path)
        stale = accept(studio, attempt_id, token)
        assert (stale.status_code, error_of(stale)[0]) == (409, "main_changed")
        assert git(baseline.path, "rev-parse", "refs/heads/main") == moved

        token = token_of(review_of(studio, attempt_id).json())
        (baseline.path / "workflow.json").write_text("the operator's own file\n")
        before = capture(baseline.path)
        conflict = accept(studio, attempt_id, token)
        assert (conflict.status_code, error_of(conflict)[0]) == (409, "working_tree_conflict")
        assert capture(baseline.path) == before
        (baseline.path / "workflow.json").unlink()

        answers = together(4, lambda _: accept(studio, attempt_id, token))
        assert [answer.status_code for answer in answers] == [200] * 4
        assert len({json.dumps(answer.json(), sort_keys=True) for answer in answers}) == 1

        _, second = finished_result(
            studio, baseline, engine, complete_run_config(budget={"seeds": [4321], "output_count": 1})
        )
        refused = accept(studio, second, "any-token")
        assert error_of(refused)[0] == "acceptance_refused" and "revision 1" in error_of(refused)[1]
    assert len(revision_commits(baseline.path)) == 1
    assert engine.launch_count() == 2


def test_a_warned_revision_reads_identically_after_the_studio_restarts(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, FAILED[1])
        accept(studio, attempt_id, token_of(review_of(studio, attempt_id).json())).raise_for_status()
        shown = studio.get(f"{REVISIONS}/1").json()
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    stored = blob(baseline.path, tip, EVIDENCE_RECORD)

    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get(f"{REVISIONS}/1").json() == shown
        assert reopened.get(shown["outputs"][0]["image"]["url"]).content == fake_png(1234)
        replay = accept(reopened, attempt_id, "a-token-from-before")
        assert (replay.status_code, replay.json()) == (200, shown)
    assert blob(baseline.path, tip, EVIDENCE_RECORD) == stored
    assert engine.launch_count() == 1
