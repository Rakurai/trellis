"""Branches as Git has them, and the thread each one keys. A branch's name is its label; the thread's id, made by
Trellis, is the key of its directory under `threads/`, so a rename or a recreated name never reads another's files."""

import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from pydantic import AwareDatetime, BaseModel

from trellis_studio.agent.operations import ReplyOperations
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git
from trellis_studio.thread import Integrates, ParentLink, PrefixUnreadable, Thread, ThreadRecord, new_record, record_in

MAIN = "main"


class RunningView(BaseModel):
    branch: str
    started_at: AwareDatetime


class BranchView(BaseModel):
    name: str
    tip: str
    main: bool
    integrates: Integrates | None
    running: bool
    approvable: bool
    """Approve is offered: an integration branch with a card that has images, and no run active."""


class Branches:
    def __init__(self, project: Path, threads: Path) -> None:
        self._project = project
        self._threads = threads
        self._fresh: dict[str, str] = {}

    def tips(self) -> dict[str, str]:
        refs = run_git(self._project, "for-each-ref", "--format=%(refname:short)%09%(objectname)", "refs/heads")
        return dict(line.split("\t") for line in refs.stdout.decode().splitlines())

    def require(self, branch: str) -> str:
        """The tip of the branch, or branch_not_found."""
        tip = self.tips().get(branch)
        if tip is None:
            raise StudioError(ErrorKind.BRANCH_NOT_FOUND, f"There is no branch named {branch}.")
        return tip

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

    def thread_directory(self, branch: str) -> Path:
        """The directory of the branch's thread: its own if a record names the branch, else one that a first message
        or card will create."""
        for directory, record in self._records():
            if record.branch == branch and not record.deleted:
                return directory
        return self._threads / self._fresh.setdefault(branch, uuid.uuid4().hex)

    def create_thread(self, branch: str, parent: ParentLink | None, integrates: Integrates | None) -> Path:
        """Make the thread of a new branch, which reads `parent`'s conversation first."""
        self._fresh.pop(branch, None)
        directory = self._threads / uuid.uuid4().hex
        directory.mkdir(parents=True)
        write_json_atomically(directory / "thread.json", new_record(directory.name, branch, parent, integrates))
        return directory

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

    def integrates(self, branch: str) -> Integrates | None:
        directory = self.thread_directory(branch)
        try:
            record = record_in(directory)
        except PrefixUnreadable:
            return None
        return None if record is None else record.integrates

    def views(self, running: str | None) -> list[BranchView]:
        tips = self.tips()
        ordered = sorted(tips, key=lambda name: (name != MAIN, name))
        return [
            BranchView(
                name=name,
                tip=tips[name],
                main=name == MAIN,
                integrates=self.integrates(name),
                running=name == running,
                approvable=False,
            )
            for name in ordered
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

    async def forget(self, branch: str) -> None:
        """Close the branch's open thread, as its branch is going."""
        thread = self._open.pop(branch, None)
        if thread is not None:
            await thread.close()

    async def close(self) -> None:
        for thread in self._open.values():
            await thread.close()
