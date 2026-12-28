"""A branch's open card: the change draft the Studio Agent prepared, and the `clo change` that Approve & Go starts.

The card is `threads/<id>/card.json`. Its state is derived, never stored: Trellis holds the child it started, so
running means that process is alive; a call it did not start (the studio was closed) is found by its recorded pid.
"""

import contextlib
import json
import os
import signal
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from subprocess import Popen
from typing import Literal

import psutil
from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.attachments import Attachments
from trellis_studio.branches import Branches, RunningView
from trellis_studio.change_request import BuiltRequest, RemovedRow, build_request, every_image_summaries, field_of
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.optimus import ErrorDocument, Optimus, ValidationProblem, read_document, read_success
from trellis_studio.thread import Integrates

CARD_FILE = "card.json"
REQUEST_FILE = "change.request.json"
CHANGE_OUT = "change.out"
CHANGE_ERR = "change.err"
NO_ANSWER = (
    "No answer came back from Optimus: the change ended without a result. "
    "Read the branch's cards to see whether it landed before you send the change again."
)


class CardRefused(Exception):
    """The card was not written; the message says what to change."""


class FileRef(BaseModel):
    """A file the card supplies. It goes to a declared input (`input`, null until assigned)."""

    attachment: str
    input: str | None = None


class FileView(FileRef):
    """A file as the card view shows it: the upload's file name labels it on the form."""

    name: str


class Problem(BaseModel):
    """One error of Optimus's verdict and the form field the studio resolves it to."""

    path: str
    code: str
    correction: str
    field: Literal["change", "context", "sample_count", "files", "row"] | None
    question_id: str | None
    """The row the error is on, when `field` is `row`."""
    attachment: str | None = None
    """The file the error is on, when `field` is `files` and the path names one."""


class Verdict(BaseModel):
    """Optimus's verdict on the stored change draft as the request it would take."""

    valid: bool
    errors: list[Problem]
    sample_count: int
    """The image count Optimus would use: the override when one is set, its default otherwise."""
    removed: list[RemovedRow]
    every_image_removed: list[RemovedRow]
    """For each row still on the form, the every-image summaries an unchecked or no-longer-boolean choice removes."""


class Row(BaseModel):
    """One question of a change draft: a question of the branch's rubric that has a row kind. The kind's labels,
    bounds and allowed values stay Optimus's and are read from `clo schema row-kinds`, not stored."""

    question_id: str
    kind_id: str
    text: str
    value: int | float | str | None
    """A number, one of the kind's allowed values, or null while unset."""
    every_image: bool = False
    """For a row of a boolean kind: the answer must be true for every image."""


class RowEdit(BaseModel):
    """A row as the agent or the operator's form states it. A row added in the form has no question id yet."""

    question_id: str | None
    kind_id: str
    text: str
    value: int | float | str | None
    every_image: bool = False


class DraftEdit(BaseModel):
    """The whole change-draft form as the operator's edit replaces it."""

    change: str
    context: str
    sample_count: int | None
    files: list[FileRef]
    rows: list[RowEdit]


class StoredCard(BaseModel):
    kind: Literal["change"]
    change: str
    files: list[FileRef]
    context: str = ""
    sample_count: int | None = None
    rows: list[Row] = []
    submitted_at: AwareDatetime | None = None
    pid: int | None = None


class Refusal(BaseModel):
    """What came back instead of a commit, in Optimus's words: its error document, or `no_answer` when the change
    ended without one. The vocabularies are open strings."""

    code: str
    category: str | None = None
    stage: str | None = None
    message: str
    guidance: str | None = None
    lesson: str | None = None
    last_durable: str | None = None
    """The commit the branch was last durable at."""
    errors: list[Problem] = []
    """The request's errors, each resolved to its field as a verdict's are."""


class OpenCard(BaseModel):
    kind: Literal["change"]
    change: str
    files: list[FileView]
    context: str
    sample_count: int | None
    rows: list[Row]
    replying: bool
    """True exactly while a reply runs on the branch's thread: the form is read-only then."""
    integrates: Integrates | None
    """The card this branch brings into Main."""
    state: Literal["draft", "running"]
    started_at: AwareDatetime | None
    refusal: Refusal | None = None
    """Why its last Approve & Go came back without a commit. The next edit clears it."""


@dataclass
class _Run:
    branch: str
    started_at: datetime
    process: Popen[bytes] | None
    """None for a run a closed studio started."""
    pid: int | None = None


def _alive(pid: int) -> bool:
    """Whether the process `pid` runs (a zombie has ended)."""
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _repeated(rows: list[RowEdit]) -> str | None:
    """The first question id that more than one row names, or None."""
    seen: set[str] = set()
    for row in rows:
        if row.question_id is not None and row.question_id in seen:
            return row.question_id
        if row.question_id is not None:
            seen.add(row.question_id)
    return None


def _with_ids(wanted: list[RowEdit]) -> list[Row]:
    """The rows as stated, a new question id for each row that has none."""
    taken = {row.question_id for row in wanted if row.question_id}
    rows: list[Row] = []
    for row in wanted:
        question_id = row.question_id
        while question_id is None or question_id in taken and row.question_id is None:
            question_id = f"q-{uuid.uuid4().hex[:8]}"
        taken.add(question_id)
        rows.append(
            Row(
                question_id=question_id,
                kind_id=row.kind_id,
                text=row.text,
                value=row.value,
                every_image=row.every_image,
            )
        )
    return rows


class OpenCards:
    def __init__(
        self,
        project: Path,
        branches: Branches,
        attachments: Attachments,
        optimus: Optimus,
        publish: Callable[[], None],
    ) -> None:
        self._project = project
        self._branches = branches
        self._attachments = attachments
        self._optimus = optimus
        self._publish = publish
        self._run: _Run | None = None
        self._replying: Callable[[str], bool] = lambda _: False
        self._changing = threading.Lock()
        """Held by every change of a card file, so clearing a finished card never takes the draft that replaced it."""

    def watch_replies(self, replying: Callable[[str], bool]) -> None:
        """Tell the cards whether a branch's thread has a reply running; the threads are built after the cards."""
        self._replying = replying

    def running(self) -> RunningView | None:
        run = self._run
        if run is not None and run.process is not None and run.process.poll() is not None:
            self._ended(run)
            run = None
        return None if run is None else RunningView(branch=run.branch, started_at=run.started_at)

    def _ended(self, run: "_Run") -> None:
        """The run Trellis holds has ended: the project changed, so read `status` again and say so."""
        if self._run is not run:
            return
        self._run = None
        self._branches.refresh()
        self._publish()

    def _runs(self, branch: str) -> bool:
        run = self.running()
        return run is not None and run.branch == branch

    def adopt(self) -> None:
        """At open: a run this studio did not start is the one whose recorded pid lives."""
        for branch in self._branches.names():
            card = self._stored(branch)
            if card is None or not card.submitted_at or not card.pid or not _alive(card.pid):
                continue
            self._run = _Run(branch, card.submitted_at, None, card.pid)
            return

    def refresh(self) -> None:
        """Each tick while a run this studio did not start lives: notice when it lets go."""
        run = self._run
        if run is None or run.process is not None:
            return
        if run.pid is None or not _alive(run.pid):
            self._ended(run)

    def _file(self, branch: str) -> Path:
        return self._branches.thread_directory(branch) / CARD_FILE

    def _stored(self, branch: str) -> StoredCard | None:
        try:
            return StoredCard.model_validate_json(self._file(branch).read_bytes())
        except FileNotFoundError:
            return None
        except ValueError as error:
            raise StudioError(
                ErrorKind.THREAD_UNREADABLE, f"The open card of {branch} cannot be read. Cancel it or restore its file."
            ) from error

    def _derive(self, branch: str, card: StoredCard) -> OpenCard | None:
        """The card is a draft or running. Once its call has ended, its success document means it is done (None)
        and its error document, or none, returns the draft with that refusal."""
        refusal = None
        state: Literal["draft", "running"] = "draft"
        if card.submitted_at is not None:
            if self._runs(branch):
                state = "running"
            else:
                directory = self._branches.thread_directory(branch)
                if read_success(directory / CHANGE_OUT, "change") is not None:
                    return None
                refusal = self._refusal(branch, card, directory)
        return OpenCard(
            kind=card.kind,
            change=card.change,
            files=[self._file_view(ref) for ref in card.files],
            context=card.context,
            sample_count=card.sample_count,
            rows=card.rows,
            replying=self._replying(branch),
            integrates=self._branches.integrates(branch),
            state=state,
            started_at=card.submitted_at,
            refusal=refusal,
        )

    def _refusal(self, branch: str, card: StoredCard, directory: Path) -> Refusal:
        document = read_document(directory / CHANGE_ERR) or read_document(directory / CHANGE_OUT)
        if document is None:
            return Refusal(code="no_answer", message=NO_ANSWER)
        return Refusal(
            code=document.code,
            category=document.category,
            stage=document.stage,
            message=document.message,
            guidance=document.guidance,
            lesson=document.lesson,
            last_durable=document.last_durable.commit if document.last_durable else None,
            errors=self._problems(branch, card, document),
        )

    def _problems(self, branch: str, card: StoredCard, document: ErrorDocument) -> list[Problem]:
        """The errors Optimus gave, each resolved to its form field as a verdict's are."""
        try:
            given = TypeAdapter(list[ValidationProblem]).validate_python((document.details or {}).get("errors", []))
        except ValidationError:
            return []
        if not given:
            return []
        try:
            built = self._built(branch, card)
            origins, assigned = built.origins, built.assigned
        except StudioError:
            origins, assigned = [], {}
        problems = []
        for error in given:
            field, question_id, attachment = field_of(error.path, origins, assigned)
            problems.append(Problem(**error.model_dump(), field=field, question_id=question_id, attachment=attachment))
        return problems

    def _built(self, branch: str, card: StoredCard) -> BuiltRequest:
        return build_request(
            branch,
            card,
            self._optimus.row_kinds(self._project),
            self._optimus.rubric(self._project, branch),
            self._attachments.file,
        )

    def _file_view(self, ref: FileRef) -> FileView:
        try:
            name = self._attachments.file(ref.attachment).name
        except StudioError:
            name = ref.attachment
        return FileView(**ref.model_dump(), name=name)

    def view(self, branch: str) -> OpenCard | None:
        card = self._stored(branch)
        return None if card is None else self._derive(branch, card)

    def settle(self) -> None:
        """Delete the open card of every change that finished with its commit, as the commit is the result."""
        for branch in self._branches.names():
            with self._changing:
                card = self._stored(branch)
                if card is not None and self._derive(branch, card) is None:
                    self._file(branch).unlink(missing_ok=True)

    def write(
        self,
        branch: str,
        change: str,
        files: list[FileRef],
        context: str = "",
        sample_count: int | None = None,
        rows: list[RowEdit] | None = None,
    ) -> OpenCard:
        """Replace the card with a draft. Its rows null seed from the branch's rubric once and keep the stored rows
        afterwards. Refusals say what to change."""
        self._branches.require(branch)
        if self._branches.integrates(branch) is not None:
            raise CardRefused("An integration branch takes no card. Approve it to bring its card into Main.")
        if not change.strip():
            raise CardRefused("A change needs an instruction for the builder. Say what to change.")
        if rows is not None and (repeated := _repeated(rows)) is not None:
            raise CardRefused(f"Two rows are the question {repeated}. Give each row its own question id.")
        for ref in files:
            try:
                self._attachments.file(ref.attachment)
            except StudioError:
                raise CardRefused(f"There is no attachment {ref.attachment}. Use an id from the message.") from None
        with self._changing:
            if self._runs(branch):
                raise CardRefused("This branch is running its card. Wait for it to finish before you change it.")
            replaced = self._stored(branch)
            stored = StoredCard(
                kind="change",
                change=change.strip(),
                files=files,
                context=context,
                sample_count=sample_count,
                rows=self._rows(branch, replaced, rows),
            )
            write_json_atomically(self._branches.ensure_thread(branch) / CARD_FILE, stored)
        self._publish()
        written = self._derive(branch, stored)
        assert written is not None
        return written

    def _rows(self, branch: str, replaced: StoredCard | None, wanted: list[RowEdit] | None) -> list[Row]:
        """The rows `wanted` names, or null: the draft's own when it has them, else the rubric's questions that have a
        row kind at the branch tip."""
        if wanted is not None:
            return _with_ids(wanted)
        if replaced is not None:
            return replaced.rows
        rubric = self._optimus.rubric(self._project, branch)
        return [
            Row(
                question_id=q["question_id"],
                kind_id=q["kind_id"],
                text=q["text"],
                value=None,
                every_image=q.get("answer_type") == "boolean" and bool(every_image_summaries(rubric, q["question_id"])),
            )
            for q in rubric.get("questions", [])
            if q.get("kind_id")
        ]

    def edit(self, branch: str, form: DraftEdit) -> OpenCard:
        """The operator's edit: the whole form replaces the draft's fields. Refused while a reply runs on the branch,
        which is the agent's turn to write."""
        self._branches.require(branch)
        if (repeated := _repeated(form.rows)) is not None:
            raise StudioError(
                ErrorKind.DRAFT_INVALID, f"Two rows are the question {repeated}. Give each row its own question id."
            )
        for ref in form.files:
            self._attachments.file(ref.attachment)
        with self._changing:
            if self._replying(branch):
                raise StudioError(
                    ErrorKind.REPLY_RUNNING, "The Studio Agent is replying, so the card is read-only. Wait for it."
                )
            if self._runs(branch):
                raise StudioError(ErrorKind.CARD_RUNNING, "The card is running. Stop it first.")
            card = self._stored(branch)
            if card is None:
                raise StudioError(ErrorKind.NO_OPEN_CARD, "This branch has no change draft to edit.")
            stored = card.model_copy(
                update={
                    "change": form.change.strip(),
                    "context": form.context,
                    "sample_count": form.sample_count,
                    "files": form.files,
                    "rows": _with_ids(form.rows),
                    "submitted_at": None,
                    "pid": None,
                }
            )
            write_json_atomically(self._file(branch), stored)
        self._publish()
        written = self._derive(branch, stored)
        assert written is not None
        return written

    def validate(self, branch: str) -> Verdict:
        """Optimus's verdict on the stored change draft, built as the request Approve & Go sends. It reads the draft
        and changes nothing, so it is allowed during a reply."""
        self._branches.require(branch)
        card = self._stored(branch)
        if card is None:
            raise StudioError(ErrorKind.NO_OPEN_CARD, "This branch has no change draft to validate.")
        built = self._built(branch, card)
        result = self._optimus.validate(self._project, "change", built.request)
        errors = []
        for error in result.errors:
            field, question_id, attachment = field_of(error.path, built.origins, built.assigned)
            errors.append(Problem(**error.model_dump(), field=field, question_id=question_id, attachment=attachment))
        return Verdict(
            valid=result.valid,
            errors=errors,
            sample_count=result.effective.sample_count,
            removed=built.removed,
            every_image_removed=built.every_image_removed,
        )

    def cancel(self, branch: str) -> None:
        self._branches.require(branch)
        with self._changing:
            if self._runs(branch):
                raise StudioError(ErrorKind.CARD_RUNNING, "The card is running. Stop it first.")
            self._file(branch).unlink(missing_ok=True)
        self._publish()

    def submit(self, branch: str) -> None:
        """Approve & Go: start `clo change` on the draft. Idempotent for one card: while it runs, a second Submit is
        refused naming the branch."""
        with self._changing:
            self._branches.require(branch)
            run = self.running()
            if "change" not in self._branches.actions(branch):
                raise StudioError(
                    ErrorKind.OPERATION_NOT_OFFERED,
                    f"Optimus does not list the operation change on {branch}, so Approve & Go is not offered there.",
                )
            card = self._stored(branch)
            if card is None:
                raise StudioError(ErrorKind.NO_OPEN_CARD, "This branch has no open card to submit.")
            if self._replying(branch):
                raise StudioError(
                    ErrorKind.REPLY_RUNNING, "The Studio Agent is replying, so the card is read-only. Wait for it."
                )
            if run is not None:
                raise StudioError(ErrorKind.RUN_ACTIVE, f"A run is active on {run.branch}. Wait for it or stop it.")
            if (activity := self._branches.answer.running) is not None:
                raise StudioError(ErrorKind.RUN_ACTIVE, f"Optimus is running {activity.operation} on {activity.on}.")
            self._approve(branch, card, self._branches.thread_directory(branch))
        self._publish()

    def _approve(self, branch: str, card: StoredCard, directory: Path) -> None:
        """Approve & Go: build the request once, have Optimus validate that document, and send that same document."""
        unassigned = [self._file_view(ref).name for ref in card.files if ref.input is None]
        if unassigned:
            raise StudioError(
                ErrorKind.DRAFT_INVALID,
                f"{', '.join(unassigned)} has no input to go to. Give each file an input, or remove it.",
            )
        built = self._built(branch, card)
        verdict = self._optimus.validate(self._project, "change", built.request)
        if not verdict.valid:
            corrections = " ".join(f"{error.path} ({error.code}): {error.correction}" for error in verdict.errors)
            raise StudioError(ErrorKind.DRAFT_INVALID, f"Optimus finds this change invalid. {corrections}".strip())
        request = directory / REQUEST_FILE
        request.write_text(json.dumps(built.request, indent=2))
        process = self._optimus.change(self._project, request, directory / CHANGE_OUT, directory / CHANGE_ERR)
        now = datetime.now(UTC)
        self._run = _Run(branch, now, process, process.pid)
        started = card.model_copy(update={"submitted_at": now, "pid": process.pid})
        write_json_atomically(directory / CARD_FILE, started)
        self._branches.refresh()

    def discard(self, branch: str) -> None:
        """Remove the thread and open card of a branch that is gone."""
        with self._changing:
            self._branches.retire(branch)
        self._publish()

    def stop(self, branch: str) -> None:
        """Interrupt the run on `branch`. It stays running until it exits: the outcome arrives as its own commits."""
        run = self.running()
        card = self._stored(branch)
        if run is None or run.branch != branch or card is None or card.pid is None:
            raise StudioError(ErrorKind.NOT_RUNNING, "This branch is not running a card.")
        with contextlib.suppress(ProcessLookupError):
            os.killpg(card.pid, signal.SIGINT)
