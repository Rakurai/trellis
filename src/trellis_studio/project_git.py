"""The plain Git reads the studio still makes about a project: none of them reads a card."""

from pathlib import Path

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git

INTEGRATION_DIFF_LIMIT = 40 * 1024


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
