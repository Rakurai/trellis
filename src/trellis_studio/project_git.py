"""The plain Git reads the studio still makes about a project: none of them reads a card."""

import re
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git

INTEGRATION_DIFF_LIMIT = 40 * 1024
_COMMIT = re.compile(r"[0-9a-f]{40}")
_KIND_PREFIX = re.compile(r"clo-[^:\s]+: ")


class CommitSummary(NamedTuple):
    """What branching and integrating need of a commit: its ID, its time and its title."""

    sha: str
    time: datetime
    title: str


class ProjectGit:
    """Reads one project's Git history. Every method blocks on Git: call it off the event loop."""

    def __init__(self, project: Path) -> None:
        self._project = project

    def workflow_difference(self, base_branch: str, sha: str) -> tuple[str, bool]:
        """How `workflow.json` at commit `sha` differs from where its branch left `base_branch`, cut at
        `INTEGRATION_DIFF_LIMIT` bytes; the flag says it was cut."""
        base = run_git(self._project, "merge-base", f"refs/heads/{base_branch}", sha, check=False)
        if base.returncode != 0:
            return "", False
        diff = run_git(self._project, "diff", "--no-color", base.stdout.decode().strip(), sha, "--", "workflow.json")
        return diff.stdout[:INTEGRATION_DIFF_LIMIT].decode(errors="replace"), len(diff.stdout) > INTEGRATION_DIFF_LIMIT

    def tip(self, branch: str) -> str:
        """The commit `branch` points at, or `branch_not_found` when Git has no such branch."""
        found = run_git(self._project, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False)
        if found.returncode != 0:
            raise StudioError(ErrorKind.BRANCH_NOT_FOUND, f"There is no branch named {branch}.")
        return found.stdout.decode().strip()

    def file(self, rev: str, path: str) -> str | None:
        shown = run_git(self._project, "show", f"{rev}:{path}", check=False)
        return shown.stdout.decode(errors="replace") if shown.returncode == 0 else None

    def count_after(self, base: str, branch: str) -> int:
        """How many commits `branch` has that `base` does not."""
        counted = run_git(self._project, "rev-list", "--count", f"{base}..refs/heads/{branch}", check=False)
        return int(counted.stdout) if counted.returncode == 0 else 0

    def commits_after(self, base: str, branch: str) -> list[str]:
        """The commits `branch` has that `base` does not, newest first."""
        listed = run_git(self._project, "rev-list", "--first-parent", f"{base}..refs/heads/{branch}", check=False)
        return listed.stdout.decode().split() if listed.returncode == 0 else []

    def summary(self, sha: str) -> CommitSummary:
        """The time and title of commit `sha`, the title being its first line without a leading `clo-<kind>: `. Only a
        full commit ID is asked about; anything else is no card."""
        missing = StudioError(ErrorKind.CARD_NOT_FOUND, "There is no card with that identifier.")
        if not _COMMIT.fullmatch(sha):
            raise missing
        shown = run_git(self._project, "show", "-s", "--format=%cI%n%s", f"{sha}^{{commit}}", check=False)
        if shown.returncode != 0:
            raise missing
        stamp, _, subject = shown.stdout.decode(errors="replace").partition("\n")
        return CommitSummary(sha, datetime.fromisoformat(stamp.strip()), _KIND_PREFIX.sub("", subject.strip(), count=1))
