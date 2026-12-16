"""Main's revisions as the project's `main` branch holds them, and the one rule that says what a revision is.

Git supplies history, trees and blobs; Trellis supplies the rule. A commit on `main`'s first-parent history is a
revision when its tree holds `main-revision.json` and the record validates: format 1, and a number one more than the
revision below it. A commit without the record is not a revision, so the marker commit is not one. A record that
exists and cannot be read or validated is a failure (`MainUnreadable`), never an empty Main. Numbers come from the
record, never from counting names or the clock. This module reads; nothing here writes to Main.
"""

import asyncio
import logging
import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt, ValidationError

from trellis_studio.conversation_position import ConversationPosition
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.git_support import run_git

logger = logging.getLogger("trellis_studio")

MAIN_REF = "refs/heads/main"
REVISION_RECORD = "main-revision.json"
EVIDENCE_RECORD = "main-evidence.json"
WORKFLOW_FILE = "workflow.json"
_CANONICAL_NUMBER = re.compile(r"[1-9][0-9]*")
UNREADABLE_MESSAGE = (
    "Main's revision records cannot be read, so its revisions cannot be shown. "
    "Restore main-revision.json in the project's main branch from its history."
)


class EmptyMain(BaseModel):
    kind: Literal["empty"] = "empty"
    revision_count: Literal[0] = 0


class RevisionsMain(BaseModel):
    kind: Literal["revisions"] = "revisions"
    revision_count: int
    latest_revision: int


class UnreadableMain(BaseModel):
    kind: Literal["unreadable"] = "unreadable"
    message: str


MainSummary = Annotated[EmptyMain | RevisionsMain | UnreadableMain, Field(discriminator="kind")]


class MainChanged(BaseModel):
    """Main advanced: how many revisions it has and the newest one's number."""

    revision_count: int
    latest_revision: int


class RevisionRecord(BaseModel):
    format: Literal[1]
    number: StrictInt
    run_config_version: str
    evaluation_version: str
    source_attempt: str
    conversation_position: ConversationPosition


@dataclass(frozen=True)
class Revision:
    commit: str
    record: RevisionRecord


class MainUnreadable(Exception):
    """Main holds a revision record that cannot be read or validated, or Git could not be read."""


def revision_number(text: str) -> int | None:
    """The number a canonical positive integer spells, otherwise None."""
    return int(text) if _CANONICAL_NUMBER.fullmatch(text) else None


class MainStore:
    """The revisions of one project's Main, read from Git, and the announcements of its advances."""

    def __init__(self, project: Path) -> None:
        self.project = project
        self._announced: set[asyncio.Queue[MainChanged]] = set()
        self.writer = asyncio.Lock()  # the one Main writer; Git's compare-and-swap guards other processes

    @contextmanager
    def announcements(self) -> Iterator[asyncio.Queue[MainChanged]]:
        """Each advance announced while the caller holds this, in order. Released on every exit."""
        queue: asyncio.Queue[MainChanged] = asyncio.Queue()
        self._announced.add(queue)
        try:
            yield queue
        finally:
            self._announced.discard(queue)

    def announce(self, changed: MainChanged) -> None:
        for queue in self._announced:
            queue.put_nowait(changed)

    def summary(self) -> EmptyMain | RevisionsMain | UnreadableMain:
        """What Main holds now. An unreadable Main is reported, logged and never raised."""
        try:
            revisions = self.revisions()
        except MainUnreadable:
            return UnreadableMain(message=UNREADABLE_MESSAGE)
        if not revisions:
            return EmptyMain()
        return RevisionsMain(revision_count=len(revisions), latest_revision=revisions[-1].record.number)

    def revision_exists(self, number: str) -> bool:
        """Whether a canonical number names a revision now. An unreadable Main has none."""
        wanted = revision_number(number)
        if wanted is None:
            return False
        try:
            return any(revision.record.number == wanted for revision in self.revisions())
        except MainUnreadable:
            return False

    def revision(self, number: str) -> Revision:
        """The revision with this number, `revision_not_found` when none, `main_unreadable` when Main cannot be read."""
        wanted = revision_number(number)
        try:
            revisions = self.revisions()
        except MainUnreadable as error:
            raise StudioError(ErrorKind.MAIN_UNREADABLE, UNREADABLE_MESSAGE) from error
        for revision in revisions:
            if revision.record.number == wanted:
                return revision
        raise StudioError(ErrorKind.REVISION_NOT_FOUND, f"Main has no revision {number}.")

    def revisions(self) -> list[Revision]:
        """Main's revisions, oldest first. Raises `MainUnreadable` (logged once) when a record cannot be trusted."""
        try:
            return self._read_revisions()
        except MainUnreadable:
            raise
        except OSError as error:
            logger.error("Main could not be read: Git could not be run")
            raise MainUnreadable from error

    def tip(self) -> str:
        """The commit `main` points at. An unreadable Main raises `MainUnreadable`."""
        result = self._git("rev-parse", "--verify", "--quiet", f"{MAIN_REF}^{{commit}}")
        if result.returncode != 0:
            logger.error("Main could not be read: it has no tip")
            raise MainUnreadable
        return result.stdout.decode().strip()

    def blob(self, commit: str, name: str) -> bytes | None:
        """A file of a revision commit, or None when the commit has no such file."""
        result = self._git("cat-file", "blob", f"{commit}:{name}")
        return result.stdout if result.returncode == 0 else None

    def _read_revisions(self) -> list[Revision]:
        if self._git("rev-parse", "--verify", "--quiet", f"{MAIN_REF}^{{commit}}").returncode != 0:
            return []
        listed = self._git("rev-list", "--first-parent", MAIN_REF, "--", REVISION_RECORD)
        if listed.returncode != 0:
            logger.error("Main could not be read: Git could not list its history")
            raise MainUnreadable
        commits = listed.stdout.decode().split()
        records = self._records(commits)
        found: list[Revision] = []
        for commit, content in reversed(list(zip(commits, records, strict=True))):
            if content is None:
                continue  # the record was removed here: not a revision
            try:
                record = RevisionRecord.model_validate_json(content)
            except ValidationError as error:
                logger.error("Main has a revision record that cannot be validated (%d problems)", error.error_count())
                raise MainUnreadable from error
            if record.number != len(found) + 1:
                logger.error("Main has a revision record out of sequence")
                raise MainUnreadable
            found.append(Revision(commit, record))
        return found

    def _records(self, commits: list[str]) -> list[bytes | None]:
        """The record each commit holds (None where it holds none), in one Git call."""
        if not commits:
            return []
        requested = "".join(f"{commit}:{REVISION_RECORD}\n" for commit in commits).encode()
        result = self._git("cat-file", "--batch", stdin=requested)
        if result.returncode != 0:
            logger.error("Main could not be read: Git could not read its revision records")
            raise MainUnreadable
        data = result.stdout
        position = 0
        records: list[bytes | None] = []
        for _ in commits:
            end = data.find(b"\n", position)
            if end < 0:
                raise self._malformed()
            header = data[position:end].split()
            position = end + 1
            if header[-1:] == [b"missing"]:
                records.append(None)
                continue
            try:
                size = int(header[2])
            except (IndexError, ValueError):
                raise self._malformed() from None
            records.append(data[position : position + size])
            position += size + 1
        return records

    @staticmethod
    def _malformed() -> MainUnreadable:
        logger.error("Main could not be read: Git answered in an unexpected form")
        return MainUnreadable()

    def _git(self, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
        return run_git(self.project, *args, stdin=stdin, check=False)
