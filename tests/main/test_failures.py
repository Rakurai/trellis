"""A failed acceptance leaves Main, the index and the working tree as they were and can be retried (slice #169, R7),
through real routes and real Git. The refusal of a working file the advance would overwrite is in `test_checkout`.
"""

import os
from pathlib import Path

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import (
    accept,
    assert_in_words,
    attempt_image,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    leave_main,
    review_of,
    reviewed_token,
    revision_commits,
)
from substitute_engine import fake_png


@pytest.mark.parametrize("checked_out", [True, False])
def test_a_changed_source_result_is_refused_and_the_operator_can_review_again_and_accept(
    baseline: BaselineProject, engine: SubstituteEngine, checked_out: bool
) -> None:
    if not checked_out:
        leave_main(baseline.path)
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        attempt_image(baseline.path, attempt_id).write_bytes(fake_png(1234) + b"edited")
        before = capture(baseline.path)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "acceptance_source_changed"
        assert_in_words(message)
        assert capture(baseline.path) == before
        assert studio.get("/api/studio").status_code == 200

        fresh = reviewed_token(studio, attempt_id)
        assert fresh != token
        assert accept(studio, attempt_id, fresh).status_code == 200
    assert len(revision_commits(baseline.path)) == 1


def test_a_vanished_retained_image_is_refused_as_a_changed_review_and_the_same_acceptance_succeeds_once_it_is_back(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    # Amended by slice #256. Before: kind `acceptance_output_unavailable` and "Output 1" in the message. Now an image
    # the review saw and the acceptance does not is a changed review (`acceptance_source_changed`); an image already
    # gone at review time is a warning (`test_operator_choice`). The stale refusal, the unchanged repository and the
    # retry after restoring the image are kept.
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        image = attempt_image(baseline.path, attempt_id)
        image.unlink()
        before = capture(baseline.path)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "acceptance_source_changed"
        assert_in_words(message)
        assert "reviewed" in message
        assert capture(baseline.path) == before
        assert studio.get("/api/studio").status_code == 200

        image.write_bytes(fake_png(1234))
        assert accept(studio, attempt_id, token).status_code == 200
    assert len(revision_commits(baseline.path)) == 1


@pytest.mark.parametrize("checked_out", [True, False])
def test_a_main_tip_other_than_the_reviewed_one_is_refused_and_a_new_review_builds_on_the_operators_commit(
    baseline: BaselineProject, engine: SubstituteEngine, checked_out: bool
) -> None:
    if not checked_out:
        leave_main(baseline.path)
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        if checked_out:
            moved = commit_on_main(baseline.path)
        else:
            git(baseline.path, "checkout", "-q", "main")
            moved = commit_on_main(baseline.path)
            git(baseline.path, "checkout", "-q", "work")
        before = capture(baseline.path)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "main_changed"
        assert_in_words(message)
        assert capture(baseline.path) == before
        assert git(baseline.path, "rev-parse", "refs/heads/main") == moved
        assert studio.get("/api/studio").status_code == 200

        assert accept(studio, attempt_id, reviewed_token(studio, attempt_id)).status_code == 200
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert git(baseline.path, "rev-parse", f"{tip}^") == moved


@pytest.mark.skipif(os.geteuid() == 0, reason="a superuser can write to a read-only directory")
@pytest.mark.parametrize("checked_out", [True, False])
def test_a_ref_git_cannot_write_leaves_everything_as_it_was_and_a_retry_succeeds_once_it_can(
    baseline: BaselineProject, engine: SubstituteEngine, checked_out: bool
) -> None:
    if not checked_out:
        leave_main(baseline.path)
    heads: Path = baseline.path / ".git" / "refs" / "heads"
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        before = capture(baseline.path)
        heads.chmod(0o555)
        try:
            response = accept(studio, attempt_id, token)

            assert response.status_code == 500
            kind, message = error_of(response)
            assert kind == "main_write_failed"
            assert_in_words(message)
            assert capture(baseline.path) == before
            assert studio.get("/api/studio").status_code == 200
            assert review_of(studio, attempt_id).json()["offer"] == {"kind": "acceptable"}
        finally:
            heads.chmod(0o755)

        assert accept(studio, attempt_id, token).status_code == 200
    assert len(revision_commits(baseline.path)) == 1
    if checked_out:
        assert git(baseline.path, "status", "--porcelain") == ""
