"""The failure branches of advancing Main that slice #169's review found untested (slice #182, R4), against real Git:
the compare-and-swap losing to an outside ref move after the reviewed tip was checked, the rollback when the final
`read-tree` fails, and a stale `main.lock` on a checked-out `main`. Each leaves the repository as it was, names its
cause in words and lets the same acceptance be retried. `test_main_failures` holds the failures found before the
advance, and `test_main_checkout` the refusal of a working file the advance would overwrite.

Nothing here stubs Git. The race is made deterministic without a sleep: the operator's commit lands inside the
studio's own sequence, at the first read after the reviewed tip was checked and before the ref is moved.
"""

import os

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import (
    accept,
    capture,
    commit_on_main,
    error_of,
    finished_result,
    leave_main,
    review_of,
    reviewed_token,
    revision_commits,
)
from test_main_failures import assert_in_words
from trellis_studio.proposal import ProposalStore


@pytest.mark.parametrize("checked_out", [True, False])
def test_an_outside_move_of_main_after_the_tip_was_checked_loses_the_swap_and_a_new_review_follows_it(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch, checked_out: bool
) -> None:
    if not checked_out:
        leave_main(baseline.path)
    moved: list[str] = []
    read_blobs = ProposalStore.workflow_bytes

    async def outside_commit_first(self: ProposalStore, version: str) -> bytes | None:
        """Acceptance reads the approved blobs just after it compared the tips and just before it moves the ref."""
        if not moved:
            if not checked_out:
                git(baseline.path, "checkout", "-q", "main")
            moved.append(commit_on_main(baseline.path))
            if not checked_out:
                git(baseline.path, "checkout", "-q", "work")
        return await read_blobs(self, version)

    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        monkeypatch.setattr(ProposalStore, "workflow_bytes", outside_commit_first)
        try:
            response = accept(studio, attempt_id, token)
            before = capture(baseline.path)
        finally:
            monkeypatch.undo()

        assert moved, "the outside commit was never made, so the swap was not raced"
        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "main_changed"
        assert_in_words(message)
        assert git(baseline.path, "rev-parse", "refs/heads/main") == moved[0]
        assert revision_commits(baseline.path) == []
        assert studio.get("/api/studio").status_code == 200

        assert accept(studio, attempt_id, reviewed_token(studio, attempt_id)).status_code == 200
        assert capture(baseline.path).main != before.main
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert git(baseline.path, "rev-parse", f"{tip}^") == moved[0]
    assert len(revision_commits(baseline.path)) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="a superuser can write to a read-only directory")
def test_a_working_tree_git_cannot_write_after_the_ref_moved_puts_the_ref_back_and_a_retry_succeeds(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """The dry run passes, the ref moves, then bringing the files fails: Main must go back to the reviewed tip."""
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        before = capture(baseline.path)
        baseline.path.chmod(0o555)  # the working tree cannot take the revision's new files; `.git` stays writable
        try:
            response = accept(studio, attempt_id, token)
            after = capture(baseline.path)
        finally:
            baseline.path.chmod(0o755)

        assert response.status_code == 500
        kind, message = error_of(response)
        assert kind == "main_write_failed"
        assert_in_words(message)
        assert after == before
        assert git(baseline.path, "status", "--porcelain", "--untracked-files=all") == ""
        assert studio.get("/api/studio").status_code == 200
        assert review_of(studio, attempt_id).json()["offer"] == {"kind": "acceptable"}

        assert accept(studio, attempt_id, token).status_code == 200
    assert len(revision_commits(baseline.path)) == 1
    assert git(baseline.path, "status", "--porcelain") == ""


def test_a_stale_lock_on_a_checked_out_main_changes_no_file_and_a_retry_succeeds_once_it_is_gone(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """The failure `git merge --ff-only` would leave half done: files changed with Main unmoved."""
    lock = baseline.path / ".git" / "refs" / "heads" / "main.lock"
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        before = capture(baseline.path)
        lock.write_text("")

        response = accept(studio, attempt_id, token)

        assert response.status_code == 500
        kind, message = error_of(response)
        assert kind == "main_write_failed"
        assert_in_words(message)
        assert capture(baseline.path) == before
        assert not (baseline.path / "workflow.json").exists()
        assert studio.get("/api/studio").status_code == 200

        lock.unlink()
        assert accept(studio, attempt_id, token).status_code == 200
    assert len(revision_commits(baseline.path)) == 1
    assert git(baseline.path, "status", "--porcelain") == ""

