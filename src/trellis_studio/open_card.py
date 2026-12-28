"""A branch's open card: what the Studio Agent prepared, and the run that Submit starts from it.

The card is `threads/<id>/card.json`. Its state is derived, never stored: Trellis holds the child it started, so
running means that process is alive; a run it did not start (the studio was closed) is found by its recorded pid and
the run lock, probed once at open and then only while such a run holds the lock. Never probe around a Submit.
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
from trellis_studio.git_support import run_git
from trellis_studio.goal import Goal
from trellis_studio.optimus import (
    RENDER_UNCHANGED,
    ErrorDocument,
    Optimus,
    RunError,
    RunResult,
    ValidationProblem,
    lock_held,
    read_document,
    read_error,
    read_result,
    read_success,
)
from trellis_studio.project_git import INTEGRATION_DIFF_LIMIT, ProjectGit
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
    """A file the card supplies. A change's file goes to a declared input (`input`, null until assigned) and has no
    `dest`; an experiment's file goes to `dest` and has no `input`."""

    attachment: str
    dest: str | None = None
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
    kind: Literal["change", "experiment"]
    change: str
    goal: Goal | None
    files: list[FileRef]
    context: str = ""
    sample_count: int | None = None
    rows: list[Row] = []
    submitted_at: AwareDatetime | None = None
    base: str | None = None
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
    kind: Literal["change", "experiment"]
    change: str
    goal: Goal | None
    goal_words: list[str]
    files: list[FileView]
    context: str
    sample_count: int | None
    rows: list[Row]
    replying: bool
    """True exactly while a reply runs on the branch's thread: the form is read-only then."""
    integrates: Integrates | None
    """The card this branch brings into Main. Its workflow difference is added to the instruction at Submit."""
    state: Literal["draft", "running", "failed"]
    started_at: AwareDatetime | None
    new_cards: int
    error: RunError | None
    refusal: Refusal | None = None
    """For a change draft: why its last Approve & Go came back without a commit. The next edit clears it."""


@dataclass
class _Run:
    branch: str
    started_at: datetime
    process: Popen[bytes] | None
    """None for a run a closed studio started."""
    pid: int | None = None
    change: bool = False
    """A change is found by its recorded pid alone; an experiment also by the run lock."""


def _alive(pid: int) -> bool:
    """Whether the process `pid` runs (a zombie has ended)."""
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _valid_dest(dest: str) -> bool:
    name = dest.removeprefix("input/")
    return dest == "workflow.json" or (
        dest.startswith("input/") and bool(name) and "/" not in name and not name.startswith(".")
    )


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
        git: ProjectGit,
        attachments: Attachments,
        optimus: Optimus,
        publish: Callable[[], None],
    ) -> None:
        self._project = project
        self._branches = branches
        self._git = git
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
        """At open: a run this studio did not start is the one whose recorded pid lives. A change is found by that pid
        alone; an experiment also needs the run lock held."""
        locked: bool | None = None
        for branch in self._branches.names():
            card = self._stored(branch)
            if card is None or not card.submitted_at or not card.pid or not _alive(card.pid):
                continue
            if card.kind == "experiment":
                locked = lock_held(self._project) if locked is None else locked
                if not locked:
                    continue
            self._run = _Run(branch, card.submitted_at, None, card.pid, card.kind == "change")
            return

    def refresh(self) -> None:
        """Each tick while a run this studio did not start lives: notice when it lets go."""
        run = self._run
        if run is None or run.process is not None:
            return
        if run.change:
            if run.pid is None or not _alive(run.pid):
                self._ended(run)
        elif not lock_held(self._project):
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
        """The card with its state, or None when its run finished with new commits and no error: it is done."""
        started = card.submitted_at
        if card.kind == "change":
            return self._derive_change(branch, card)
        new, error, state = 0, None, "draft"
        if started is not None and card.base is not None:
            new = self._git.count_after(card.base, branch)
            run = self.running()
            if run is not None and run.branch == branch:
                state = "running"
            else:
                error = read_error(self._branches.thread_directory(branch) / "run.err")
                if error is None and new > 0:
                    return None
                state, error = "failed", error or self._no_commit(branch)
        return OpenCard(
            kind=card.kind,
            change=card.change,
            goal=card.goal,
            goal_words=[] if card.goal is None else card.goal.words(),
            files=[self._file_view(ref) for ref in card.files],
            context=card.context,
            sample_count=card.sample_count,
            rows=card.rows,
            replying=self._replying(branch),
            integrates=self._branches.integrates(branch),
            state=state,  # type: ignore[arg-type]  # one of the three literals above
            started_at=started,
            new_cards=new,
            error=error,
        )

    def _derive_change(self, branch: str, card: StoredCard) -> OpenCard | None:
        """A change card is a draft or running. Once its call has ended, its success document means it is done (None)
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
            goal=None,
            goal_words=[],
            files=[self._file_view(ref) for ref in card.files],
            context=card.context,
            sample_count=card.sample_count,
            rows=card.rows,
            replying=self._replying(branch),
            integrates=self._branches.integrates(branch),
            state=state,
            started_at=card.submitted_at,
            new_cards=0,
            error=None,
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

    def _no_commit(self, branch: str) -> RunError:
        """Why a run that reported no error made no card, in Optimus's words when it gave any."""
        result = self.last_run(branch)
        reason = result.stop_reason if result is not None else None
        return RunError(code="no_commit", message=reason or "The run ended without a commit.")

    def view(self, branch: str) -> OpenCard | None:
        card = self._stored(branch)
        return None if card is None else self._derive(branch, card)

    def last_run(self, branch: str) -> RunResult | None:
        return read_result(self._branches.thread_directory(branch) / "run.out")

    def settle(self) -> None:
        """Delete the open card of every run that finished with its cards, as its commits are the result."""
        for branch in self._branches.names():
            with self._changing:
                card = self._stored(branch)
                if card is not None and self._derive(branch, card) is None:
                    self._file(branch).unlink(missing_ok=True)

    def start_draft(self, branch: str) -> None:
        """The empty experiment card a new branch opens with, for the agent to fill."""
        empty = StoredCard(kind="experiment", change="", goal=None, files=[])
        with self._changing:
            write_json_atomically(self._branches.ensure_thread(branch) / CARD_FILE, empty)
        self._publish()

    def write(
        self,
        branch: str,
        kind: Literal["change", "experiment"],
        change: str,
        goal: Goal | None,
        files: list[FileRef],
        context: str = "",
        sample_count: int | None = None,
        rows: list[RowEdit] | None = None,
    ) -> OpenCard:
        """Replace the card with a draft. A change draft has no goal; its rows null seed from the branch's rubric once
        and keep the stored rows afterwards. An experiment with no goal keeps the goal of the card it replaces, which
        may not be committed yet. Refusals say what to change."""
        self._branches.require(branch)
        default = self._branches.default
        if kind == "experiment" and branch == default:
            raise CardRefused(
                f"An experiment cannot run on Main, the default branch ({default}). "
                "Branch from a card, then explore on that branch."
            )
        if kind == "change" and self._branches.integrates(branch) is not None:
            raise CardRefused("An integration branch runs one experiment. Write an experiment card.")
        if kind == "change" and goal is not None:
            raise CardRefused("A change has no goal. Leave the goal null; a goal belongs to an experiment card.")
        if kind == "change" and not change.strip():
            raise CardRefused("A change needs an instruction for the builder. Say what to change.")
        if rows is not None and (repeated := _repeated(rows)) is not None:
            raise CardRefused(f"Two rows are the question {repeated}. Give each row its own question id.")
        if kind == "experiment" and (context or sample_count is not None or rows is not None):
            raise CardRefused("An experiment has no context, sample count or rows. Leave them empty and null.")
        for ref in files:
            if ref.dest is not None and not _valid_dest(ref.dest):
                raise CardRefused(f"{ref.dest} is not a place a file can go. Use workflow.json or input/<file name>.")
            try:
                self._attachments.file(ref.attachment)
            except StudioError:
                raise CardRefused(f"There is no attachment {ref.attachment}. Use an id from the message.") from None
            if kind == "change" and ref.dest is not None:
                raise CardRefused("A change's file goes to a declared input. Leave dest null and name the input.")
            if kind == "experiment" and ref.input is not None:
                raise CardRefused("An experiment's file goes to a place. Leave input null and give the dest.")
            if kind == "experiment" and ref.dest is None:
                raise CardRefused("An experiment's file needs a dest: workflow.json or input/<file name>.")
        with self._changing:
            if self._runs(branch):
                raise CardRefused("This branch is running its card. Wait for it to finish before you change it.")
            replaced = self._stored(branch)
            if kind == "change":
                stored = StoredCard(
                    kind=kind,
                    change=change.strip(),
                    goal=None,
                    files=files,
                    context=context,
                    sample_count=sample_count,
                    rows=self._rows(branch, replaced, rows),
                )
            else:
                if goal is None and replaced is not None:
                    goal = replaced.goal
                if goal is None and self._git.file(f"refs/heads/{branch}", "goal.yaml") is None:
                    raise CardRefused("This branch has no goal to keep, so nothing could be scored. Write the goal.")
                stored = StoredCard(kind=kind, change=change.strip(), goal=goal, files=files)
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
        if replaced is not None and replaced.kind == "change":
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
            if ref.dest is not None:
                raise StudioError(
                    ErrorKind.ATTACHMENT_INVALID,
                    "A change's file goes to a declared input, not a place. Leave dest null; use input.",
                )
            self._attachments.file(ref.attachment)
        with self._changing:
            if self._replying(branch):
                raise StudioError(
                    ErrorKind.REPLY_RUNNING, "The Studio Agent is replying, so the card is read-only. Wait for it."
                )
            if self._runs(branch):
                raise StudioError(ErrorKind.CARD_RUNNING, "The card is running. Stop it first.")
            card = self._stored(branch)
            if card is None or card.kind != "change":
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
                    "base": None,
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
        if card is None or card.kind != "change":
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
        """Start the run. Idempotent for one card: while it runs, a second Submit is refused naming the branch."""
        with self._changing:
            self._branches.require(branch)
            card = self._stored(branch)
            if card is None:
                raise StudioError(ErrorKind.NO_OPEN_CARD, "This branch has no open card to submit.")
            if card.kind == "change" and self._replying(branch):
                raise StudioError(
                    ErrorKind.REPLY_RUNNING, "The Studio Agent is replying, so the card is read-only. Wait for it."
                )
            if (run := self.running()) is not None:
                raise StudioError(ErrorKind.RUN_ACTIVE, f"A run is active on {run.branch}. Wait for it or stop it.")
            directory = self._branches.thread_directory(branch)
            if card.kind == "change":
                self._approve(branch, card, directory)
                self._publish()
                return
            tip = self._git.tip(branch)
            files = self._files(branch, card, directory / "run")
            instruction = card.change or RENDER_UNCHANGED
            if (source := self._branches.integrates(branch)) is not None:
                instruction = self._with_difference(instruction, source)
            process = self._optimus.launch(
                self._project, branch, instruction, files, directory / "run.out", directory / "run.err"
            )
            now = datetime.now(UTC)
            self._run = _Run(branch, now, process, process.pid)
            submitted = card.model_copy(update={"submitted_at": now, "base": tip, "pid": process.pid})
            write_json_atomically(directory / CARD_FILE, submitted)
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
        self._run = _Run(branch, now, process, process.pid, change=True)
        started = card.model_copy(update={"submitted_at": now, "pid": process.pid, "base": None})
        write_json_atomically(directory / CARD_FILE, started)
        self._branches.refresh()

    def _with_difference(self, instruction: str, source: Integrates) -> str:
        """The instruction and what the source card's branch changed since it left the default branch, for the builder
        to bring in."""
        default = self._branches.default
        difference, cut = self._git.workflow_difference(default, source.sha)
        note = f"\n[cut: only the first {INTEGRATION_DIFF_LIMIT // 1024} KB is shown]" if cut else ""
        return (
            f"{instruction}\n\nCard {source.sha[:7]} ({source.title}) is being integrated. "
            f"Its branch changed workflow.json as below since it left Main ({default}). "
            f"Bring this change into the workflow; part of it may already be applied.\n"
            f"```diff\n{difference or '(no difference)'}{note}\n```"
        )

    def delete_branch(self, branch: str) -> None:
        """Delete the Git branch with its thread and open card, unless its run has started."""
        with self._changing:
            if self._runs(branch):
                raise StudioError(ErrorKind.BRANCH_PROTECTED, f"{branch} cannot be deleted: it is running.")
            run_git(self._project, "branch", "-D", branch)
            self._branches.retire(branch)
        self._publish()

    def discard(self, branch: str) -> None:
        """Remove the thread and open card of a branch that is gone."""
        with self._changing:
            self._branches.retire(branch)
        self._publish()

    def _files(self, branch: str, card: StoredCard, run_directory: Path) -> dict[str, Path]:
        run_directory.mkdir(parents=True, exist_ok=True)
        files: dict[str, Path] = {}
        if card.goal is not None:
            files["goal.yaml"] = run_directory / "goal.yaml"
            files["goal.yaml"].write_text(card.goal.yaml())
        if self._git.file(f"refs/heads/{branch}", "clo/policy.yaml") is None:
            files["clo/policy.yaml"] = run_directory / "policy.yaml"
            files["clo/policy.yaml"].write_text(self._optimus.policy())
        for ref in card.files:
            if ref.dest is not None:
                files[ref.dest] = self._attachments.file(ref.attachment)
        return files

    def stop(self, branch: str) -> None:
        """Interrupt the run on `branch`. It stays running until it exits: the outcome arrives as its own commits."""
        run = self.running()
        card = self._stored(branch)
        if run is None or run.branch != branch or card is None or card.pid is None:
            raise StudioError(ErrorKind.NOT_RUNNING, "This branch is not running a card.")
        with contextlib.suppress(ProcessLookupError):
            os.killpg(card.pid, signal.SIGINT)
