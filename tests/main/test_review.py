"""Reviewing a result before accepting it as Main (slice #169, R1 and R2), through real routes and real Git, with the
substitute engine shaped to report real scores. The wire contract is in `main_support`. No real render.

The substitute reports `aesthetic` 0.8125 and `adherence` 0.5 for its one output. Trellis computes no verdict: the
review shows the checks the engine recorded, and the operator may choose any result.
"""

from typing import Any

from attempt_support import approve, await_state, started_attempt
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


def kinds(review: dict[str, Any]) -> list[str]:
    return [refusal["kind"] for refusal in review["offer"].get("refusals", [])]


def test_a_result_reviews_as_acceptable_with_what_accepting_would_publish_and_changes_nothing(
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
        assert [slot["status"] for slot in evidence["slots"]] == ["scored"]
        assert evidence["slots"][0]["scores"] == {"aesthetic": 0.8125}
        assert evidence["slots"][0]["image"]["kind"] == "available"
        assert evidence["warnings"] == []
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


def test_checks_the_engine_recorded_as_failed_or_unverified_warn_by_name_and_slot_and_never_refuse(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    recorded = {
        "required.hat": {"status": "failed", "reason": "No hat was visible."},
        "forbidden.watermark": "unverified",
        "required.scarf": True,
    }
    engine.report(outputs=[{"checks": recorded}])
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        before = capture(baseline.path)

        review = review_of(studio, attempt_id).json()

        assert capture(baseline.path) == before

    assert review["offer"] == {"kind": "acceptable"}
    warnings = review["evidence"]["warnings"]
    assert [(w["kind"], w["check"], w["slot_id"]) for w in warnings] == [
        ("check_failed", "required.hat", "output-1"),
        ("check_unverified", "forbidden.watermark", "output-1"),
    ]
    assert warnings[0]["message"] == "required.hat failed for Output 1. No hat was visible."
    # The statuses the warnings repeat stay visible as the engine recorded them, passed ones included.
    (slot,) = review["evidence"]["slots"]
    assert [(c["name"], c["status"]) for c in slot["checks"]] == [
        ("required.hat", "failed"),
        ("forbidden.watermark", "unverified"),
        ("required.scarf", "passed"),
    ]
    assert slot["scores"] == {"aesthetic": 0.8125} and slot["image"]["kind"] == "available"


def test_a_present_slot_whose_retained_image_is_gone_is_acceptable_with_a_warning_and_never_claims_an_image(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    # Superseded by slice #256: the old test expected one `output_unavailable` refusal for this slot. The missing image
    # is now evidence to explain (S6.1), and the slot must not claim an image it does not have.
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        attempt_image(baseline.path, attempt_id).unlink()

        review = review_of(studio, attempt_id).json()

    assert review["offer"] == {"kind": "acceptable"}
    (warning,) = review["evidence"]["warnings"]
    assert warning["kind"] == "image_unavailable" and warning["slot_id"] == "output-1"
    assert "Output 1" in warning["message"] and warning["message"].endswith(".")
    (slot,) = review["evidence"]["slots"]
    assert slot["image"] == {"kind": "unavailable"} and slot["scores"] == {"aesthetic": 0.8125}


def test_reviewing_an_attempt_that_does_not_exist_is_explained_in_words(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        response = review_of(studio, "no-such-attempt")

    assert response.status_code == 404
    assert error_of(response)[0] == "attempt_not_found"
    assert git(baseline.path, "rev-parse", "refs/heads/main")
