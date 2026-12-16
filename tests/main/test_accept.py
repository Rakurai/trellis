"""Accepting a qualifying result as Main revision 1 (slice #169, R3, R5, R6, R8 to R10), through real routes and real
Git, with the substitute engine shaped to report real scores. The wire contract is in `main_support`. No real render.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from attempt_support import check, config_with
from baseline_support import (
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
)
from conftest import git
from fake_agent import FakeAgent
from main_support import (
    EVIDENCE_RECORD,
    MARKER_COMMIT_MESSAGE,
    REVISION_RECORD,
    accept,
    acceptance,
    attempt_image,
    blob,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    next_named_event,
    review_of,
    reviewed_token,
    revision_commits,
    sha256,
    together,
    tree_names,
)
from position_support import converse
from proposal_support import FakeNodeTypes
from qualification_support import at_least
from substitute_engine import DIAGNOSTIC, fake_png

REVISIONS = "/api/project/main/revisions"


def another_seed(seed: int) -> dict[str, object]:
    """A different proposal version, so a second result can be approved while the first stays as it is."""
    return complete_run_config(budget={"seeds": [seed], "output_count": 1})


def test_accepting_publishes_revision_one_as_one_commit_with_the_documented_tree_and_a_clean_working_tree(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    marker_commit = git(baseline.path, "rev-parse", "refs/heads/main")
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        review = review_of(studio, attempt_id).json()

        response = accept(studio, attempt_id, token)

        assert response.status_code == 200
        revision = response.json()
        assert studio.get(f"{REVISIONS}/1").json() == revision
        assert studio.get("/api/studio").json()["project"]["main"] == {
            "kind": "revisions",
            "revision_count": 1,
            "latest_revision": 1,
        }
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert revision_commits(baseline.path) == [tip]
    assert git(baseline.path, "rev-parse", f"{tip}^") == marker_commit
    assert git(baseline.path, "log", "-1", "--format=%s", marker_commit) == MARKER_COMMIT_MESSAGE
    assert git(baseline.path, "log", "-1", "--format=%B", tip) == f"Main revision 1: result {attempt_id}"
    assert git(baseline.path, "log", "-1", "--format=%an <%ae> | %cn <%ce>", tip) == (
        "Trellis <trellis@localhost> | Trellis <trellis@localhost>"
    )
    assert tree_names(baseline.path, tip) == sorted(
        ["trellis-project.json", "workflow.json", "run-config.json", REVISION_RECORD, EVIDENCE_RECORD]
    )
    assert blob(baseline.path, tip, "workflow.json") == WORKFLOW_BYTES
    assert blob(baseline.path, tip, "run-config.json") == blob(baseline.path, version, "run-config.json")
    assert json.loads(blob(baseline.path, tip, REVISION_RECORD)) == {
        "format": 1,
        "number": 1,
        "run_config_version": version,
        "evaluation_version": "ev-1",
        "source_attempt": attempt_id,
        "conversation_position": {"kind": "empty"},
    }
    assert json.loads(blob(baseline.path, tip, EVIDENCE_RECORD)) == {
        "format": 1,
        "evaluation_version": "ev-1",
        "verdicts": review["evidence"]["verdicts"],
        "outputs": [
            {
                "slot_id": "output-1",
                "index": 1,
                "status": "scored",
                "scores": {"aesthetic": 0.8125},
                "detections": None,
                "image": {"attempt_id": attempt_id, "slot_id": "output-1", "sha256": sha256(fake_png(1234))},
            }
        ],
        "aggregates": {"aesthetic": 0.8125, "weighted_blend": 0.0},
    }
    assert git(baseline.path, "status", "--porcelain") == ""
    assert revision["number"] == 1
    assert revision["source"] == review["source"]
    assert revision["workflow"] == review["evidence"]["workflow"]
    assert revision["verdicts"] == review["evidence"]["verdicts"]
    assert [slot["image"]["kind"] for slot in revision["outputs"]] == ["available"]
    assert engine.launch_count() == 1


def test_the_revision_holds_no_image_bytes_engine_text_or_engine_path(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()
        (launch,) = engine.invocations()
    for name in tree_names(baseline.path, "refs/heads/main"):
        content = blob(baseline.path, "refs/heads/main", name)
        assert fake_png(1234) not in content
        assert DIAGNOSTIC.encode() not in content
        assert str(launch.run_dir).encode() not in content
        assert b"substitute-image" not in content


def test_a_revision_records_the_conversation_position_the_result_came_from_and_unknown_stays_unknown(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "Make it moodier")
        _, from_conversation = finished_result(studio, baseline, engine)
        accept(studio, from_conversation, reviewed_token(studio, from_conversation)).raise_for_status()
        assert json.loads(blob(baseline.path, "refs/heads/main", REVISION_RECORD))["conversation_position"] == {
            "kind": "at_revision",
            "revision": 4,
        }
        assert studio.get(f"{REVISIONS}/1").json()["source"]["conversation_position"] == {
            "kind": "at_revision",
            "revision": 4,
        }

    unknown_project = BaselineProject(baseline.path.parent / "unknown-position")
    with open_studio(unknown_project.path, engine) as studio:
        _, attempt_id = finished_result(studio, unknown_project, engine)
        record = unknown_project.path / ".git" / "trellis-studio" / "attempts" / attempt_id / "attempt.json"
        document = json.loads(record.read_text())
        del document["conversation_position"]
        record.write_text(json.dumps(document))

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

    assert json.loads(blob(unknown_project.path, "refs/heads/main", REVISION_RECORD))["conversation_position"] == {
        "kind": "unknown"
    }


def test_retrying_acceptance_returns_the_same_revision_after_a_double_click_a_restart_and_a_renamed_project(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        first = accept(studio, attempt_id, token)
        second = accept(studio, attempt_id, token)
        assert first.status_code == second.status_code == 200
        assert second.json() == first.json()
        # A token that no longer describes anything still finds the result's own revision.
        assert accept(studio, attempt_id, "stale-token").json() == first.json()
    tip = git(baseline.path, "rev-parse", "refs/heads/main")

    renamed = tmp_path / "renamed-project"
    shutil.move(baseline.path, renamed)
    with open_studio(renamed, engine) as reopened:
        retried = accept(reopened, attempt_id, token)
        assert retried.status_code == 200 and retried.json() == first.json()
        assert reopened.get(f"{REVISIONS}/1").json() == first.json()
    assert git(renamed, "rev-parse", "refs/heads/main") == tip
    assert len(revision_commits(renamed)) == 1
    assert engine.launch_count() == 1


def test_two_interleaved_accepts_of_one_result_produce_one_revision_and_both_receive_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)

        answers = together(4, lambda _: accept(studio, attempt_id, token))

    assert [answer.status_code for answer in answers] == [200] * 4
    assert len({json.dumps(answer.json(), sort_keys=True) for answer in answers}) == 1
    assert len(revision_commits(baseline.path)) == 1
    assert git(baseline.path, "rev-list", "--count", "refs/heads/main") == "2"


def test_two_interleaved_accepts_of_different_results_produce_one_revision_and_the_other_is_refused(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, first_attempt = finished_result(studio, baseline, engine)
        _, second_attempt = finished_result(studio, baseline, engine, another_seed(4321))
        attempts = [first_attempt, second_attempt]
        tokens = {attempt: reviewed_token(studio, attempt) for attempt in attempts}

        answers = together(2, lambda i: accept(studio, attempts[i], tokens[attempts[i]]))

        by_status = sorted(answers, key=lambda answer: answer.status_code)
        winner, loser = by_status
        assert (winner.status_code, loser.status_code) == (200, 409)
        assert winner.json()["number"] == 1
        kind, message = error_of(loser)
        assert kind == "acceptance_refused" and "revision 1" in message
        lost = next(a for a, answer in zip(attempts, answers, strict=True) if answer is loser)
        refused = review_of(studio, lost).json()
        assert [r["kind"] for r in refused["offer"]["refusals"]] == ["main_has_revision"]
        assert refused["offer"]["refusals"][0]["revision"] == 1
    assert len(revision_commits(baseline.path)) == 1


@pytest.mark.parametrize("situation", ["unqualified", "main_has_revision"])
def test_a_result_that_cannot_be_accepted_is_refused_in_words_and_main_is_left_alone(
    baseline: BaselineProject, engine: SubstituteEngine, situation: str
) -> None:
    expected: tuple[str, ...]
    with open_studio(baseline.path, engine) as studio:
        if situation == "unqualified":
            failing = config_with(check("floor", "aesthetic", at_least(0.9)))
            _, attempt_id = finished_result(studio, baseline, engine, failing)
            expected = ("Floor", "Output 1")
        else:
            _, earlier = finished_result(studio, baseline, engine)
            accept(studio, earlier, reviewed_token(studio, earlier)).raise_for_status()
            _, attempt_id = finished_result(studio, baseline, engine, another_seed(9))
            expected = ("revision 1",)
        before = capture(baseline.path)

        response = accept(studio, attempt_id, "any-token")

        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "acceptance_refused"
        assert all(fragment in message for fragment in expected)
        assert capture(baseline.path) == before
        assert studio.get("/api/studio").status_code == 200
    assert len(revision_commits(baseline.path)) == (1 if situation == "main_has_revision" else 0)


def test_reviewing_and_accepting_never_contact_comfyui_launch_the_engine_or_start_an_attempt(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
    attempts = sorted(path.name for path in (baseline.path / ".git" / "trellis-studio" / "attempts").iterdir())

    class Forbidden(FakeNodeTypes):
        calls = 0

        async def installed_node_types(self) -> Any:
            Forbidden.calls += 1
            raise AssertionError("acceptance asked ComfyUI which node types are installed")

    with open_studio(baseline.path, engine, Forbidden()) as studio:
        token = reviewed_token(studio, attempt_id)
        accept(studio, attempt_id, token).raise_for_status()
        accept(studio, attempt_id, token).raise_for_status()
        studio.get(f"{REVISIONS}/1").raise_for_status()

    assert Forbidden.calls == 0
    assert engine.launch_count() == 1
    assert sorted(path.name for path in (baseline.path / ".git" / "trellis-studio" / "attempts").iterdir()) == attempts


def test_accepting_leaves_the_results_outputs_and_other_attempts_in_the_project(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        _, other = finished_result(studio, baseline, engine, another_seed(9))
        other_view = studio.get(f"/api/project/attempts/{other}").json()

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

        assert studio.get(f"/api/project/attempts/{other}").json() == other_view
        view = studio.get(f"/api/project/attempts/{attempt_id}").json()
        assert view["state"] == "complete" and view["result"] is not None
        image = studio.get(f"/api/project/attempts/{attempt_id}/outputs/output-1/image")
        assert image.status_code == 200 and image.content == fake_png(1234)
        assert attempt_image(baseline.path, other).read_bytes() == fake_png(9)


def test_accepting_announces_the_change_on_the_project_event_stream(
    baseline: BaselineProject, engine: SubstituteEngine, start_server: Any
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)

    served = start_server(baseline.path, None, FakeNodeTypes())
    token = reviewed_token_over_http(served.http, attempt_id)
    with served.events() as stream:
        served.http.post(acceptance(attempt_id), json={"review_token": token}).raise_for_status()

        assert next_named_event(stream, "main") == {"revision_count": 1, "latest_revision": 1}
    assert served.http.get("/api/studio").json()["project"]["main"]["latest_revision"] == 1


def reviewed_token_over_http(http: Any, attempt_id: str) -> str:
    review = http.get(f"/api/project/attempts/{attempt_id}/acceptance").json()
    assert review["offer"] == {"kind": "acceptable"}
    return str(review["evidence"]["review_token"])


def test_other_work_on_main_is_kept_and_the_revision_follows_the_operators_tip(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    operator_commit = commit_on_main(baseline.path)
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert git(baseline.path, "rev-parse", f"{tip}^") == operator_commit
    assert "operator.txt" in tree_names(baseline.path, tip)
    assert json.loads(blob(baseline.path, tip, REVISION_RECORD))["number"] == 1
