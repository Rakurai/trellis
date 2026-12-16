"""Reviewing a result before accepting it as Main (slice #169, R1 and R2), through real routes and real Git, with the
substitute engine shaped to report real scores. The wire contract is in `main_support`. No real render.

The substitute reports `aesthetic` 0.8125 and `adherence` 0.5 for its one output, so the default run config (an
aesthetic floor of 0.7) qualifies. A real baseline cannot qualify yet because its scorer is a placeholder.
"""

from typing import Any

import pytest

from baseline_support import SLOT, BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import (
    attempt_image,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    review_of,
    sha256,
)
from substitute_engine import fake_png
from test_baseline_approval import approve
from test_baseline_qualification import at_least, check, config_with
from test_baseline_restart import await_state, started_attempt


def kinds(review: dict[str, Any]) -> list[str]:
    return [refusal["kind"] for refusal in review["offer"].get("refusals", [])]


def test_a_qualifying_result_reviews_as_acceptable_with_what_accepting_would_publish_and_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        before = capture(baseline.path)

        response = review_of(studio, attempt_id)

        review = response.json()
        assert response.status_code == 200
        assert review["attempt_id"] == attempt_id
        assert review["offer"] == {"kind": "acceptable"}
        assert review["source"] == {
            "attempt_id": attempt_id,
            "link": f"/results/{attempt_id}",
            "conversation_position": {"kind": "empty"},
        }
        evidence = review["evidence"]
        assert evidence["run_config_version"] == version
        assert evidence["evaluation_version"] == "ev-1"
        assert evidence["workflow"]["nodes"] == [
            {"id": "1", "type": "LoadImage", "title": SLOT},
            {"id": "2", "type": "SaveImage", "title": None},
        ]
        assert evidence["workflow"]["image_slots"] == [SLOT]
        assert evidence["verdicts"] == [
            {
                "check_id": "aesthetic-floor",
                "label": "Aesthetic floor",
                "kind": "required",
                "scope": "per_output",
                "slot_id": "output-1",
                "verdict": "passed",
            }
        ]
        assert [slot["status"] for slot in evidence["slots"]] == ["scored"]
        assert evidence["slots"][0]["scores"] == {"aesthetic": 0.8125, "adherence": 0.5}
        assert evidence["slots"][0]["image"]["kind"] == "available"
        assert evidence["missed_optional_targets"] == []
        assert isinstance(evidence["review_token"], str) and evidence["review_token"]
        assert review_of(studio, attempt_id).json() == review
        # Reading changes nothing, and the output can still be downloaded without accepting.
        assert capture(baseline.path) == before
        image = studio.get(evidence["slots"][0]["image"]["url"])
        assert image.status_code == 200 and image.content == fake_png(1234)
    assert engine.launch_count() == 1


def test_the_review_token_follows_the_evidence_and_the_main_tip_it_was_computed_against(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)

        def token() -> str:
            return str(review_of(studio, attempt_id).json()["evidence"]["review_token"])

        first = token()
        commit_on_main(baseline.path)
        after_operator_commit = token()
        original = attempt_image(baseline.path, attempt_id).read_bytes()
        attempt_image(baseline.path, attempt_id).write_bytes(original + b"changed")
        after_changed_image = token()
        attempt_image(baseline.path, attempt_id).write_bytes(original)

        assert len({first, after_operator_commit, after_changed_image}) == 3
        assert token() == after_operator_commit
    assert sha256(original) == sha256(fake_png(1234))


def test_a_result_that_is_still_running_has_no_evidence_to_publish_and_is_refused_in_words(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)

        review = review_of(studio, attempt_id).json()

    assert review["evidence"] is None
    assert kinds(review) == ["running"]
    assert "running" in review["offer"]["refusals"][0]["message"].lower()


def test_an_interrupted_result_is_refused_because_the_engine_never_reported_an_end(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id, _, run_id = started_attempt(studio, engine, version)
        engine.kill(run_id)
        await_state(studio, attempt_id, "interrupted")

        review = review_of(studio, attempt_id).json()

    assert review["offer"]["kind"] == "refused"
    assert "interrupted" in kinds(review)
    message = next(r["message"] for r in review["offer"]["refusals"] if r["kind"] == "interrupted")
    assert "interrupted" in message.lower() and "end" in message.lower()


@pytest.mark.parametrize(
    ("threshold", "cause"),
    [
        pytest.param(at_least(0.9), "failed", id="a required check fails"),
        pytest.param(None, "missing_evidence", id="a required check is unverified for want of evidence"),
    ],
)
def test_a_result_that_does_not_qualify_is_refused_naming_the_check_and_the_slot(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    threshold: dict[str, object] | None,
    cause: str,
) -> None:
    absent: dict[str, object] = {"kind": "detection", "holds_when": "absent"}
    required = check("floor", "aesthetic", threshold) if threshold else check("clean", "watermark", absent)
    label = "Floor" if threshold else "Clean"
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, config_with(required))

        review = review_of(studio, attempt_id).json()

    assert review["offer"]["kind"] == "refused"
    assert kinds(review) == ["not_qualified"]
    refusal = review["offer"]["refusals"][0]
    assert refusal["reasons"] == [
        {"check_id": required["id"], "label": label, "slot_id": "output-1", "cause": cause}
    ]
    assert label in refusal["message"] and "Output 1" in refusal["message"]
    assert review["evidence"]["verdicts"][0]["verdict"] in {"failed", "unverified"}


def test_a_missed_optional_target_is_shown_on_the_review_and_does_not_refuse_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    config = config_with(
        check("floor", "aesthetic", at_least(0.7)), check("polish", "aesthetic", at_least(0.95), kind="optional")
    )
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine, config)

        review = review_of(studio, attempt_id).json()

    assert review["offer"] == {"kind": "acceptable"}
    assert review["evidence"]["missed_optional_targets"] == [
        {"check_id": "polish", "label": "Polish", "slot_id": "output-1", "cause": "failed"}
    ]


def test_a_present_slot_whose_retained_image_is_gone_is_refused_in_words(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        attempt_image(baseline.path, attempt_id).unlink()

        review = review_of(studio, attempt_id).json()

    assert kinds(review) == ["output_unavailable"]
    refusal = review["offer"]["refusals"][0]
    assert refusal["slot_id"] == "output-1" and "Output 1" in refusal["message"]


def test_reviewing_an_attempt_that_does_not_exist_is_explained_in_words(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        response = review_of(studio, "no-such-attempt")

    assert response.status_code == 404
    assert error_of(response)[0] == "attempt_not_found"
    assert git(baseline.path, "rev-parse", "refs/heads/main")
