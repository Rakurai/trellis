"""Integrating branches and which of them offer Approve, kept apart from the open card."""

from pathlib import Path

from trellis_studio.branches import Branches, BranchView, OriginView, RunningView
from trellis_studio.errors import ErrorBody, ErrorKind, StudioError
from trellis_studio.iteration_documents import Exploration, Iteration, Run
from trellis_studio.iterations import Iterations
from trellis_studio.open_card import OpenCards
from trellis_studio.optimus import Optimus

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
        iterations: Iterations,
        open_cards: OpenCards,
        optimus: Optimus,
    ) -> None:
        self._project = project
        self._branches = branches
        self._iterations = iterations
        self._open_cards = open_cards
        self._optimus = optimus

    def views(self, running: RunningView | None, reported_branch: str | None = None) -> list[BranchView]:
        """The branches, each with whether Approve is offered on it."""
        self._branches.ensure_current()
        answer = self._branches.answer
        views = []
        integrable = "integrate" in self._branches.actions(answer.default_branch)
        for listed in answer.branches:
            name = listed.name
            integrates = self._branches.integrates(name)
            has_images, failure = False, None
            if integrates is not None and running is None and answer.running is None and integrable:
                try:
                    has_images = self._has_images(name)
                except StudioError as error:
                    failure = ErrorBody(kind=error.kind, message=error.message, optimus=error.optimus)
            views.append(
                BranchView(
                    name=name,
                    origin=None if listed.from_ is None else OriginView(**listed.from_.model_dump()),
                    current=listed.current or None,
                    has_initial_artifact=answer.initial_artifact is not None,
                    default=name == answer.default_branch,
                    integrates=integrates,
                    actions=listed.actions,
                    running=(running.branch if running else reported_branch) == name,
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

    def approve(self, branch: str) -> str:
        """Squash an integration branch into the default branch with `clo integrate` and return its new commit. The
        branch is gone afterwards; the caller closes its thread and then discards it."""
        self._branches.require(branch)
        target = self._branches.default
        if "integrate" not in self._branches.actions(target):
            raise StudioError(
                ErrorKind.OPERATION_NOT_OFFERED,
                f"Optimus does not list the operation integrate on {target}, the branch {branch} integrates into, "
                "so Approve is not offered.",
            )
        view = next(view for view in self.views(self._open_cards.running()) if view.name == branch)
        if view.approve_failure is not None:
            failure = view.approve_failure
            raise StudioError(failure.kind, failure.message, failure.optimus)
        if not view.approvable:
            raise StudioError(ErrorKind.NOT_APPROVABLE, NOT_APPROVABLE)
        source = self._branches.integrates(branch)
        assert source is not None
        commit = self._optimus.integrate(self._project, branch, target, f"Integrate: {source.title}").commit_sha
        self._branches.refresh()
        return commit
