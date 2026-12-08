"""restore_target against the state a SIGTERM leaves: run branch checked out, orphan worktree."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from helpers import ORIGINAL_BRANCH, run_git

from trellis.cleanup import CleanupError, restore_target

RUN_BRANCH = "clo/experiments/20260101T000000-abc123"


def leave_sigterm_state(target: Path) -> Path:
    """Run branch checked out in the main worktree plus a detached worktree under .clo-worktrees."""
    run_git(target, "checkout", "-b", RUN_BRANCH)
    orphan = target / ".clo-worktrees" / "wt-abc123-exp-001"
    run_git(target, "worktree", "add", "--detach", str(orphan))
    return orphan


def test_restores_branch_and_removes_the_orphan_worktree(target: Path) -> None:
    orphan = leave_sigterm_state(target)
    restore_target(target, ORIGINAL_BRANCH)
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH
    assert not orphan.exists()
    assert str(orphan.name) not in run_git(target, "worktree", "list", "--porcelain")


def test_removes_an_orphan_worktree_with_uncommitted_changes(target: Path) -> None:
    orphan = leave_sigterm_state(target)
    (orphan / "scratch.txt").write_text("half-written")
    restore_target(target, ORIGINAL_BRANCH)
    assert not orphan.exists()


def test_a_clean_target_is_success_and_repeatable(target: Path) -> None:
    restore_target(target, ORIGINAL_BRANCH)
    restore_target(target, ORIGINAL_BRANCH)
    assert run_git(target, "branch", "--show-current") == ORIGINAL_BRANCH


def test_a_leftover_directory_without_a_worktree_entry_is_pruned_cleanly(target: Path) -> None:
    orphan = leave_sigterm_state(target)
    run_git(target, "checkout", ORIGINAL_BRANCH)
    shutil.rmtree(orphan)
    restore_target(target, ORIGINAL_BRANCH)
    assert "wt-abc123" not in run_git(target, "worktree", "list", "--porcelain")


def test_other_worktrees_are_left_alone(target: Path, tmp_path: Path) -> None:
    other = tmp_path / "elsewhere"
    run_git(target, "worktree", "add", "--detach", str(other))
    leave_sigterm_state(target)
    restore_target(target, ORIGINAL_BRANCH)
    assert other.exists()


def test_a_missing_original_branch_is_a_failure(target: Path) -> None:
    leave_sigterm_state(target)
    with pytest.raises(CleanupError):
        restore_target(target, "no-such-branch")
    assert run_git(target, "branch", "--show-current") == RUN_BRANCH


def test_a_non_repository_is_a_failure(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(CleanupError):
        restore_target(plain, ORIGINAL_BRANCH)


def test_a_branch_name_matching_a_tracked_file_is_never_taken_for_a_path(target: Path) -> None:
    (target / "docs").write_text("a tracked file named like the lost branch\n")
    run_git(target, "add", "docs")
    run_git(target, "commit", "-m", "add docs")
    leave_sigterm_state(target)

    with pytest.raises(CleanupError):
        restore_target(target, "docs")

    assert run_git(target, "branch", "--show-current") == RUN_BRANCH
