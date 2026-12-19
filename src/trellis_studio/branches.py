"""Branches as Git has them, and the thread each one keys. A branch's name is its label; the thread's id, made by
Trellis, is the key of its directory under `threads/`, so a rename or a recreated name never reads another's files."""

import uuid
from collections.abc import Callable
from pathlib import Path

from pydantic import AwareDatetime, BaseModel

from trellis_studio.agent.operations import ReplyOperations
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git
from trellis_studio.thread import Integrates, PrefixUnreadable, Thread, new_record, record_in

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

    def thread_directory(self, branch: str) -> Path:
        """The directory of the branch's thread: its own if a record names the branch, else one that a first message
        or card will create."""
        for record_file in sorted(self._threads.glob("*/thread.json")):
            try:
                record = record_in(record_file.parent)
            except PrefixUnreadable:
                raise StudioError(
                    ErrorKind.THREAD_UNREADABLE,
                    f"A thread record in {record_file.parent} cannot be read. Restore or remove its files.",
                ) from None
            if record is not None and record.branch == branch:
                return record_file.parent
        return self._threads / self._fresh.setdefault(branch, uuid.uuid4().hex)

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
                name=name, tip=tips[name], main=name == MAIN, integrates=self.integrates(name), running=name == running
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

    async def close(self) -> None:
        for thread in self._open.values():
            await thread.close()
