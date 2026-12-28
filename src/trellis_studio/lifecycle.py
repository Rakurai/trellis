"""Making, deleting and integrating branches: the changes of a branch's existence, kept apart from its open card."""

from datetime import UTC, datetime
from pathlib import Path

from trellis_studio.branches import Branches, BranchView, OriginView, RunningView
from trellis_studio.errors import ErrorBody, ErrorKind, StudioError
from trellis_studio.git_support import run_git
from trellis_studio.iteration_documents import Exploration, Iteration, Run
from trellis_studio.iterations import Iterations
from trellis_studio.open_card import OpenCards
from trellis_studio.optimus import Optimus
from trellis_studio.project_git import ProjectGit
from trellis_studio.thread import Integrates, ParentLink, PrefixUnreadable, record_in, shared_count

NOT_APPROVABLE = "Approve is offered only for an integration branch with a card that has images and no run active."


def _has_file(run: Run) -> bool:
    """Whether a sample of `run` names a file that exists inside the run's `output_dir`, `..` and links resolved."""
    try:
        root = Path(run.output_dir).resolve()
        for sample in run.samples:
            for name in sample.files:
                found = (root / name).resolve()
                if found.is_file() and found.is_relative_to(root):
                    return True
    except (OSError, ValueError):
        return False
    return False


class Lifecycle:
    def __init__(
        self,
        project: Path,
        branches: Branches,
        git: ProjectGit,
        iterations: Iterations,
        open_cards: OpenCards,
        optimus: Optimus,
    ) -> None:
        self._project = project
        self._branches = branches
        self._git = git
        self._iterations = iterations
        self._open_cards = open_cards
        self._optimus = optimus

    def views(self, running: RunningView | None) -> list[BranchView]:
        """The branches, each with whether Approve is offered on it."""
        answer = self._branches.answer
        views = []
        for listed in answer.branches:
            name = listed.name
            integrates = self._branches.integrates(name)
            has_images, failure = False, None
            if integrates is not None and running is None:
                try:
                    has_images = self._has_images(name)
                except StudioError as error:
                    failure = ErrorBody(kind=error.kind, message=error.message, optimus=error.optimus)
            views.append(
                BranchView(
                    name=name,
                    origin=None if listed.from_ is None else OriginView(**listed.from_.model_dump()),
                    current=listed.current or None,
                    default=name == answer.default_branch,
                    integrates=integrates,
                    running=running is not None and running.branch == name,
                    approvable=has_images,
                    approve_failure=failure,
                )
            )
        return views

    def _has_images(self, branch: str) -> bool:
        """Whether the branch's history, every page of it, has an iteration (or a try of an exploration) with a sample
        file that exists inside its run's `output_dir`. A history that cannot be read raises its `StudioError`."""
        number: int | None = 1
        while number is not None:
            page = self._iterations.page(branch, number)
            for item in page.items:
                if item.branch != branch:
                    continue
                tries = [item] if isinstance(item, Iteration) else item.tries if isinstance(item, Exploration) else []
                if any(_has_file(run) for found in tries for run in found.runs):
                    return True
            number = page.next_page
        return False

    def create(self, name: str, source: str, integrates: str | None, parent: str | None) -> BranchView:
        """A branch from card `source`; an integration branch starts at the default branch's tip whatever `source`
        says. Its thread reads `parent`'s conversation (by default the branch that holds the card) up to the card's
        time."""
        bad = f"{name!r} is not a name Git accepts for a branch."
        if not name or name.startswith("-") or name == "HEAD":
            raise StudioError(ErrorKind.INVALID_BRANCH_NAME, bad)
        if run_git(self._project, "check-ref-format", f"refs/heads/{name}", check=False).returncode != 0:
            raise StudioError(ErrorKind.INVALID_BRANCH_NAME, bad)
        if name in self._branches.names():
            raise StudioError(ErrorKind.BRANCH_EXISTS, f"A branch named {name} already exists.")
        link: Integrates | None = None
        if integrates is not None:
            card = self._git.summary(integrates)
            link = Integrates(sha=card.sha, title=card.title)
            default = self._branches.default
            start, parent, cutoff = self._git.tip(default), default, datetime.now(UTC)
        else:
            card = self._git.summary(source)
            start, parent, cutoff = card.sha, parent or self._holder(card.sha), card.time
        self._branches.require(parent)
        made = run_git(self._project, "branch", name, start, check=False)
        if made.returncode != 0:
            raise StudioError(ErrorKind.INVALID_BRANCH_NAME, f"Git cannot make a branch named {name} here.")
        self._branches.create_thread(name, self._link(parent, cutoff), link)
        self._branches.refresh()
        self._open_cards.start_draft(name)
        return next(view for view in self.views(self._open_cards.running()) if view.name == name)

    def _holder(self, sha: str) -> str:
        """The branch whose conversation a card belongs to: the default branch if it holds the card, else the holder
        nearest it."""
        holders = run_git(self._project, "for-each-ref", "--contains", sha, "--format=%(refname:short)", "refs/heads")
        names = holders.stdout.decode().split()
        default = self._branches.default
        if default in names:
            return default

        def ahead(branch: str) -> tuple[int, str]:
            count = run_git(self._project, "rev-list", "--count", f"{sha}..refs/heads/{branch}").stdout
            return int(count), branch

        return min(names, key=ahead)

    def _link(self, parent: str, cutoff: datetime) -> ParentLink | None:
        """The first entries of `parent`'s conversation that predate `cutoff`; none when it has no conversation."""
        directory = self._branches.thread_directory(parent)
        try:
            if record_in(directory) is None:
                return None
            return ParentLink(thread_id=directory.name, count=shared_count(directory.parent, directory.name, cutoff))
        except PrefixUnreadable:
            raise StudioError(
                ErrorKind.THREAD_UNREADABLE, f"The conversation on {parent} cannot be read, so it cannot be shared."
            ) from None

    def check_deletable(self, branch: str) -> None:
        self._branches.require(branch)
        run = self._open_cards.running()
        if branch == self._branches.default or (run is not None and run.branch == branch):
            raise StudioError(
                ErrorKind.BRANCH_PROTECTED, f"{branch} cannot be deleted: it is the default branch or it is running."
            )

    def delete(self, branch: str) -> None:
        self.check_deletable(branch)
        self._open_cards.delete_branch(branch)
        self._branches.refresh()

    def approve(self, branch: str) -> str:
        """Squash an integration branch into the default branch with `clo integrate` and return its new commit. The
        branch is gone afterwards; the caller closes its thread and then discards it."""
        self._branches.require(branch)
        view = next(view for view in self.views(self._open_cards.running()) if view.name == branch)
        if view.approve_failure is not None:
            failure = view.approve_failure
            raise StudioError(failure.kind, failure.message, failure.optimus)
        if not view.approvable:
            raise StudioError(ErrorKind.NOT_APPROVABLE, NOT_APPROVABLE)
        source = self._branches.integrates(branch)
        assert source is not None
        target = self._branches.default
        commit = self._optimus.integrate(self._project, branch, target, f"Integrate: {source.title}").commit_sha
        self._branches.refresh()
        return commit
