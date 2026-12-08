"""Undo what a killed `clo` leaves behind: orphan worktrees and a run branch left checked out."""

from __future__ import annotations

import subprocess
from pathlib import Path

from trellis.errors import TrellisError

_GIT_TIMEOUT = 60
_WORKTREE_DIR = ".clo-worktrees"


class CleanupError(TrellisError):
    """A git call failed while restoring the target, so the target may still be dirty."""


def _git(target: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=target,
            check=False,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CleanupError(f"git {args[0]} failed in {target}: {exc}") from exc
    if result.returncode != 0:
        raise CleanupError(f"git {' '.join(args[:2])} failed in {target}: {result.stderr.strip()}")
    return result.stdout


def _orphan_worktrees(target: Path) -> list[Path]:
    orphan_root = (target / _WORKTREE_DIR).resolve()
    paths = [
        Path(line.removeprefix("worktree "))
        for line in _git(target, "worktree", "list", "--porcelain").splitlines()
        if line.startswith("worktree ")
    ]
    return [p for p in paths if p.resolve().is_relative_to(orphan_root)]


def restore_target(target: Path, original_branch: str) -> None:
    """Remove orphan `.clo-worktrees` entries and check out `original_branch`.

    A target that is already clean is success. A failed git call raises CleanupError, as does a
    run branch with uncommitted tracked changes, which is never discarded.
    """
    for worktree in _orphan_worktrees(target):
        _git(target, "worktree", "remove", "--force", str(worktree))
    _git(target, "worktree", "prune")
    current = _git(target, "branch", "--show-current").strip()
    if current != original_branch:
        if _git(target, "status", "--porcelain", "--untracked-files=no").strip():
            raise CleanupError(
                f"branch {current} in {target} has uncommitted changes; commit or discard them, "
                "then run `trellis stop` again"
            )
        _git(target, "checkout", original_branch, "--")
