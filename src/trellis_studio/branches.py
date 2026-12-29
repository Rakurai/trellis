"""Branches as Optimus's `status` lists them, and the thread each one keys. A branch's name is its label; the thread's
id, made by Trellis, is the key of its directory under `threads/`, so a rename or a recreated name never reads
another's files."""

import logging
import shutil
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import AwareDatetime, BaseModel

from trellis_studio.agent.operations import ReplyOperations
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.project_documents import Project
from trellis_studio.thread import (
    ParentLink,
    PrefixUnreadable,
    Thread,
    ThreadRecord,
    new_record,
    record_in,
    shared_count,
)

logger = logging.getLogger("trellis_studio")


class RunningView(BaseModel):
    branch: str
    started_at: AwareDatetime


class OriginView(BaseModel):
    branch: str
    iteration: str


class BranchView(BaseModel):
    name: str
    origin: OriginView | None
    """The branch and iteration this branch was made from; null for the first branch."""
    current: str | None
    """The branch's current Iteration, or null while it has none."""
    has_initial_artifact: bool = False
    default: bool
    running: bool
    actions: list[str]
    """The operations Optimus's latest `status` lists for this branch, in its words."""


class Branches:
    """The branches of the project as the latest `status` answer lists them, and their threads. The answer is read
    when the project opens and again by `refresh`; every other read is of that answer."""

    def __init__(self, threads: Path, first: Project, read_status: Callable[[], Project]) -> None:
        self._threads = threads
        self._answer = first
        self._read_status = read_status
        self._failed = False
        self._fresh: dict[str, str] = {}

    @property
    def answer(self) -> Project:
        return self._answer

    @property
    def default(self) -> str:
        return self._answer.default_branch

    def names(self) -> list[str]:
        """The branches in Optimus's order."""
        return [branch.name for branch in self._answer.branches]

    def actions(self, branch: str) -> list[str]:
        """The operations the latest answer lists for `branch`, in Optimus's words; empty for an unlisted branch."""
        self.ensure_current()
        return next((listed.actions for listed in self._answer.branches if listed.name == branch), [])

    def ensure_current(self) -> None:
        """Retry a failed post-operation read before displaying or authorizing actions."""
        if self._failed:
            self.refresh(required=True)

    def refresh(self, *, required: bool = False) -> None:
        """Read `status` again. When Optimus cannot answer, the last answer stays and the failure is logged."""
        try:
            self._answer = self._read_status()
            self._failed = False
        except StudioError as error:
            self._failed = True
            if required:
                raise
            logger.warning("The branch list could not be refreshed: %s", error.message)

    def require(self, branch: str) -> None:
        """Nothing when the latest answer lists `branch`; branch_not_found otherwise. A name the answer lacks is asked
        of Optimus once more first, as the branch may have been made since (by a change this studio did not see)."""
        if branch not in self.names():
            self.refresh(required=True)
        if branch not in self.names():
            raise StudioError(ErrorKind.BRANCH_NOT_FOUND, f"There is no branch named {branch}.")

    def _records(self) -> list[tuple[Path, ThreadRecord]]:
        found = []
        for record_file in sorted(self._threads.glob("*/thread.json")):
            try:
                record = record_in(record_file.parent)
            except PrefixUnreadable:
                raise StudioError(
                    ErrorKind.THREAD_UNREADABLE,
                    f"A thread record in {record_file.parent} cannot be read. Restore or remove its files.",
                ) from None
            if record is not None:
                found.append((record_file.parent, record))
        return found

    def conversations(self) -> set[str]:
        """Branches with a live conversation or an allocated directory, including those loaded before restart."""
        return {record.branch for _, record in self._records() if not record.deleted} | self._fresh.keys()

    def thread_directory(self, branch: str) -> Path:
        """The directory of the branch's thread: its own if a record names the branch, else one that a first message
        or card will create."""
        for directory, record in self._records():
            if record.branch == branch and not record.deleted:
                return directory
        return self._threads / self._fresh.setdefault(branch, uuid.uuid4().hex)

    def retire(self, branch: str) -> None:
        """Remove the thread of a branch that is gone, or hide it while a child still reads its conversation.
        Holding the open-card lock is the caller's duty."""
        self._fresh.pop(branch, None)
        by_id = {directory.name: (directory, record) for directory, record in self._records()}
        current = next((entry for entry in by_id.values() if entry[1].branch == branch and not entry[1].deleted), None)
        while current is not None:
            directory, record = current
            if any(other.parent and other.parent.thread_id == record.thread_id for _, other in by_id.values()):
                (directory / "card.json").unlink(missing_ok=True)
                write_json_atomically(directory / "thread.json", record.model_copy(update={"deleted": True}))
                return
            shutil.rmtree(directory)
            del by_id[record.thread_id]
            parent = by_id.get(record.parent.thread_id) if record.parent else None
            current = parent if parent is not None and parent[1].deleted else None

    def ensure_thread(self, branch: str) -> Path:
        """The directory of the branch's thread, with its record made if the branch has none yet."""
        directory = self.thread_directory(branch)
        if record_in(directory) is None:
            directory.mkdir(parents=True, exist_ok=True)
            write_json_atomically(directory / "thread.json", new_record(directory.name, branch))
        return directory

    def inherit(self, child: str, parent: str, ended_at: datetime) -> None:
        """Link the new conversation to the prefix through the chosen card."""
        source = self.ensure_thread(parent)
        link = ParentLink(thread_id=source.name, count=shared_count(self._threads, source.name, ended_at))
        directory = self.thread_directory(child)
        directory.mkdir(parents=True, exist_ok=True)
        write_json_atomically(directory / "thread.json", new_record(directory.name, child, link))

    def views(self, active_branch: str | None) -> list[BranchView]:
        project = self.answer
        return [
            BranchView(
                name=b.name,
                origin=OriginView(**b.from_.model_dump()) if b.from_ else None,
                current=b.current,
                has_initial_artifact=project.initial_artifact is not None,
                default=b.name == project.default_branch,
                running=b.name == active_branch,
                actions=b.actions,
            )
            for b in project.branches
        ]


class Threads:
    """The open `Thread` of each branch, made on first use."""

    def __init__(
        self,
        branches: Branches,
        agent_directory: Path,
        agent: AgentRuntime | None,
        operations: Callable[[str], Callable[[], ReplyOperations]],
        on_change: Callable[[str, int], None],
    ) -> None:
        self._branches = branches
        self._agent_directory = agent_directory
        self._agent = agent
        self._operations = operations
        self._on_change = on_change
        self._open: dict[str, Thread] = {}

    def of(self, branch: str) -> Thread:
        self._branches.require(branch)
        if branch not in self._open:
            self._open[branch] = Thread(
                self._branches.thread_directory(branch),
                self._agent_directory,
                self._agent,
                self._operations(branch),
                branch=branch,
                on_change=self._on_change,
            )
        return self._open[branch]

    def replying(self, branch: str) -> bool:
        """Whether a reply is running on the branch's thread."""
        thread = self._open.get(branch)
        return thread is not None and thread.replying

    async def forget(self, branch: str) -> None:
        """Close the branch's open thread, as its branch is going."""
        thread = self._open.pop(branch, None)
        if thread is not None:
            await thread.close()

    async def close(self) -> None:
        for thread in self._open.values():
            await thread.close()
