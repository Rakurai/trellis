"""Advancing Main with the project's `main` branch checked out or not, against real Git.

Mechanism confirmed in design against Git 2.50. A plumbing-built commit whose parent is the reviewed tip is published by
`update-ref refs/heads/main <new> <reviewed>` alone when `main` is not the checked-out branch. When it is, the same
update is preceded by `read-tree -m -u -n <reviewed> <new>` (a dry run that refuses before changing anything when a
working file would be overwritten) and followed by `read-tree -m -u <reviewed> <new>`, which brings the index and the
working tree and leaves the operator's other changes alone. `git merge --ff-only` is not used: it brings the working
tree before it updates the ref, so a ref that cannot be locked (a stale `main.lock`, an unwritable directory) leaves the
files changed with Main unmoved. Updating the ref alone leaves a checked-out `main` with a stale index, which Git shows
as staged deletions of the revision's files.
"""

from pathlib import Path

import pytest

from baseline_support import WORKFLOW_BYTES, BaselineProject, SubstituteEngine, open_studio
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

REVISION_FILES = {"workflow.json", "run-config.json", "main-revision.json", "main-evidence.json"}
TARGET_FILES = {"template.json", "goal.yaml", "bindings.yaml", "clo/manifest.json"}  # the full set: test_accepted_root


def test_with_main_checked_out_the_index_and_working_tree_come_with_it_and_other_work_is_not_touched(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    commit_on_main(baseline.path, "notes.txt", "committed notes\n")
    (baseline.path / "notes.txt").write_text("notes edited by the operator\n")
    (baseline.path / "staged.txt").write_text("staged by the operator\n")
    git(baseline.path, "add", "staged.txt")
    (baseline.path / "untracked.txt").write_text("untracked\n")
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        before = capture(baseline.path)

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

    after = capture(baseline.path)
    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert after.head == before.head == "refs/heads/main"
    assert git(baseline.path, "rev-parse", "HEAD") == tip
    assert (baseline.path / "workflow.json").read_bytes() == WORKFLOW_BYTES
    assert set(after.files) >= REVISION_FILES | TARGET_FILES
    assert set(before.files) <= set(after.files)
    assert {name: after.files[name] for name in before.files} == before.files
    # Only the revision's files are new to the index; the operator's edit, staged file and untracked file remain.
    assert after.status.splitlines() == before.status.splitlines()
    assert "A  staged.txt" in after.status and "M notes.txt" in after.status and "?? untracked.txt" in after.status


def test_with_main_checked_out_the_accepted_files_show_with_a_clean_status(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

    assert git(baseline.path, "status", "--porcelain", "--untracked-files=all") == ""
    assert set(git(baseline.path, "ls-files").splitlines()) >= REVISION_FILES
    assert git(baseline.path, "diff", "--stat", "HEAD") == ""


def test_with_another_branch_checked_out_only_the_main_ref_moves(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    leave_main(baseline.path)
    (baseline.path / "wip.txt").write_text("work in progress\n")
    (baseline.path / "staged.txt").write_text("staged\n")
    git(baseline.path, "add", "staged.txt")
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        before = capture(baseline.path)

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

    after = capture(baseline.path)
    assert after.main != before.main
    assert git(baseline.path, "rev-parse", "refs/heads/main") == after.main
    assert (after.head, after.index, after.status) == (before.head, before.index, before.status)
    assert after.files == before.files
    assert after.head == "refs/heads/work"
    assert not (baseline.path / "workflow.json").exists()
    assert len(revision_commits(baseline.path)) == 1


def test_the_revision_is_made_under_trellis_whatever_the_users_signing_hooks_and_identity_say(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    hooks, ran = tmp_path / "hooks", tmp_path / "hook-ran"
    hooks.mkdir()
    for name in ("pre-commit", "post-commit", "post-merge", "post-checkout", "reference-transaction"):
        hook = hooks / name
        hook.write_text(f"#!/bin/sh\necho {name} >> {ran}\n")
        hook.chmod(0o755)
    for key, value in [
        ("core.hooksPath", str(hooks)),
        ("user.name", "Someone Else"),
        ("user.email", "someone@example.com"),
        ("commit.gpgsign", "true"),
        ("gpg.program", "/nonexistent/gpg"),
    ]:
        git(baseline.path, "config", "--local", key, value)
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        ran.unlink(missing_ok=True)

        accept(studio, attempt_id, reviewed_token(studio, attempt_id)).raise_for_status()

    tip = git(baseline.path, "rev-parse", "refs/heads/main")
    assert git(baseline.path, "log", "-1", "--format=%an <%ae> | %cn <%ce>", tip) == (
        "Trellis <trellis@localhost> | Trellis <trellis@localhost>"
    )
    assert "gpgsig" not in git(baseline.path, "cat-file", "commit", tip)
    assert not ran.exists()


@pytest.mark.parametrize("working_file", ["untracked", "modified", "staged"])
def test_a_working_file_the_advance_would_overwrite_refuses_it_before_anything_changes_and_a_retry_succeeds(
    baseline: BaselineProject, engine: SubstituteEngine, working_file: str
) -> None:
    git(baseline.path, "config", "--local", "merge.autostash", "true")
    if working_file != "untracked":
        commit_on_main(baseline.path, "workflow.json", "a workflow the operator committed\n")
    with open_studio(baseline.path, engine) as studio:
        _, attempt_id = finished_result(studio, baseline, engine)
        token = reviewed_token(studio, attempt_id)
        if working_file == "untracked":
            (baseline.path / "workflow.json").write_text("the operator's own file\n")
        else:
            (baseline.path / "workflow.json").write_text("the operator's edit\n")
        if working_file == "staged":
            git(baseline.path, "add", "workflow.json")
        before = capture(baseline.path)

        response = accept(studio, attempt_id, token)

        assert response.status_code == 409
        kind, message = error_of(response)
        assert kind == "working_tree_conflict"
        assert "workflow.json" in message
        assert not any(raw in message.lower() for raw in ("fatal", "error:", "aborting", "read-tree", "update-ref"))
        assert capture(baseline.path) == before
        assert studio.get("/api/studio").status_code == 200
        assert review_of(studio, attempt_id).json()["offer"] == {"kind": "acceptable"}
        assert revision_commits(baseline.path) == []

        if working_file == "staged":
            git(baseline.path, "reset", "-q", "--", "workflow.json")
        if working_file == "untracked":
            (baseline.path / "workflow.json").unlink()
        else:
            git(baseline.path, "checkout", "--", "workflow.json")
        retried = accept(studio, attempt_id, token)

        assert retried.status_code == 200 and retried.json()["number"] == 1
    assert len(revision_commits(baseline.path)) == 1
    assert (baseline.path / "workflow.json").read_bytes() == WORKFLOW_BYTES
    assert git(baseline.path, "status", "--porcelain") == ""
