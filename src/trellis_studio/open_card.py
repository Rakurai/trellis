"""A branch's open card: the change or exploration draft the operator and the Studio Agent edit, and the blocking
`clo change` or `clo optimize` that Submit sends.

The draft is `threads/<id>/card.json`. Sending is held in memory only: a background thread waits for the call, and the
draft is cleared once status reports the work running (`accepted`) or the call returns. Optimus owns every other fact
about the running work.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel

from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.attachments import Attachments
from trellis_studio.branches import Branches
from trellis_studio.change_request import DraftProblems, build_request
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.optimus import Optimus

logger = logging.getLogger("trellis_studio")

CARD_FILE = "card.json"

Kind = Literal["change", "explore", "integrate"]


class CardRefused(Exception):
    """The card was not written; the message says what to change."""


class FileRef(BaseModel):
    """A file the card supplies. It goes to a declared input (`input`, null until assigned)."""

    attachment: str
    input: str | None = None


class FileView(FileRef):
    """A file as the card view shows it: the upload's file name labels it on the form."""

    name: str


class FieldProblem(BaseModel):
    field: str
    message: str


class Refusal(BaseModel):
    """Why the last Submit left the draft: Optimus's code and message, with the fields to correct."""

    code: str
    message: str
    fields: list[FieldProblem] | None = None


class DraftEdit(BaseModel):
    """The whole change-draft form as the operator's edit replaces it."""

    change: str
    context: str
    sample_count: int
    files: list[FileRef]
    questions: list[dict[str, Any]]
    summaries: list[dict[str, Any]]
    controls: dict[str, Any]
    reference: str | None
    inputs: dict[str, Any]
    kind: Kind = "change"
    source: str | None = None
    conditions: list[dict[str, Any]] = []
    goal: str = ""
    scope: str = ""
    max_tries: int = 1
    first_idea: str | None = None
    objective: dict[str, Any] | None = None


class StoredCard(DraftEdit):
    refusal: Refusal | None = None


class OpenCard(BaseModel):
    kind: Kind
    source: str | None
    conditions: list[dict[str, Any]]
    goal: str
    scope: str
    max_tries: int
    first_idea: str | None
    objective: dict[str, Any] | None
    change: str
    context: str
    sample_count: int
    files: list[FileView]
    questions: list[dict[str, Any]]
    summaries: list[dict[str, Any]]
    controls: dict[str, Any]
    reference: str | None
    inputs: dict[str, Any]
    replying: bool
    """True exactly while a reply runs on the branch's thread: the form is read-only then."""
    state: Literal["draft", "running"]
    started_at: AwareDatetime | None
    refusal: Refusal | None


def _refusal_of(error: StudioError) -> Refusal:
    failure = error.optimus
    if failure is None:
        return Refusal(code=error.kind.value, message=error.message)
    fields = [FieldProblem(field=item["field"], message=item["message"]) for item in failure.fields]
    return Refusal(code=failure.code, message=error.message, fields=fields or None)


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
        self._sending: dict[str, datetime] = {}
        self._replying: Callable[[str], bool] = lambda _: False
        self._changing = threading.Lock()
        """Held by every change of a card file or of what is sending."""

    def watch_replies(self, replying: Callable[[str], bool]) -> None:
        """Tell the cards whether a branch's thread has a reply running; the threads are built after the cards."""
        self._replying = replying

    def form(self, branch: str, action: Kind = "change", source: str | None = None) -> dict[str, Any]:
        """Optimus's Form for a change, an exploration or an integration of `source` into `branch`."""
        self._branches.require(branch)
        context: dict[str, Any] = {"action": action, "branch": branch}
        if action == "integrate":
            context["source"] = source
        return self._optimus.call("schema", self._project, context)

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

    def _view(self, branch: str, card: StoredCard) -> OpenCard:
        started = self._sending.get(branch)
        return OpenCard(
            **card.model_dump(exclude={"files", "refusal"}),
            files=[self._file_view(ref) for ref in card.files],
            replying=self._replying(branch),
            state="draft" if started is None else "running",
            started_at=started,
            refusal=card.refusal,
        )

    def _file_view(self, ref: FileRef) -> FileView:
        try:
            name = self._attachments.file(ref.attachment).name
        except StudioError:
            name = ref.attachment
        return FileView(**ref.model_dump(), name=name)

    def view(self, branch: str) -> OpenCard | None:
        card = self._stored(branch)
        return None if card is None else self._view(branch, card)

    def _check_files(self, files: list[FileRef]) -> None:
        for ref in files:
            self._attachments.file(ref.attachment)

    def write(
        self,
        branch: str,
        change: str,
        files: list[FileRef] | None,
        context: str = "",
        sample_count: int | None = None,
        questions: list[dict[str, Any]] | None = None,
        summaries: list[dict[str, Any]] | None = None,
        controls: dict[str, Any] | None = None,
        reference: str | None = None,
        *,
        kind: Kind | None = None,
        source: str | None = None,
        conditions: list[dict[str, Any]] | None = None,
        goal: str | None = None,
        scope: str | None = None,
        max_tries: int | None = None,
        first_idea: str | None = None,
        objective: dict[str, Any] | None = None,
    ) -> OpenCard:
        """The agent's draft. A new card starts from the form's defaults; an omitted part of an existing card stays
        as it is. Switching the kind, or an integration's source, starts again from the other form's defaults. An
        empty `first_idea` clears it. Refusals say what to change."""
        self._branches.require(branch)
        try:
            self._check_files(files or [])
        except StudioError:
            raise CardRefused("An attachment named in files does not exist. Use an id from the message.") from None
        with self._changing:
            if branch in self._sending:
                raise CardRefused("This branch is sending its card. Wait for it to finish before you change it.")
            previous = self._stored(branch)
            wanted = kind or (previous.kind if previous is not None else "change")
            wanted_source = None
            if wanted == "integrate":
                wanted_source = source or (previous.source if previous is not None else None)
                if wanted_source is None:
                    raise CardRefused("An integration needs a source iteration. Name the iteration to integrate.")
            same = previous is not None and previous.kind == wanted and previous.source == wanted_source
            base = previous if previous is not None and same else self._seed(branch, wanted, wanted_source)
            if wanted == "change" and not change.strip():
                raise CardRefused("A change needs an instruction for the builder. Say what to change.")
            new_goal = base.goal if goal is None else goal
            if wanted != "change" and not new_goal.strip():
                raise CardRefused("An exploration or integration needs a goal. Say what to improve.")
            stored = StoredCard(
                kind=wanted,
                source=wanted_source,
                conditions=[] if wanted == "change" else (base.conditions if conditions is None else conditions),
                change=change if wanted == "change" else "",
                goal=new_goal,
                scope=base.scope if scope is None else scope,
                max_tries=base.max_tries if max_tries is None else max_tries,
                first_idea=base.first_idea if first_idea is None else (first_idea or None),
                objective=base.objective if objective is None else objective,
                context=context or base.context,
                sample_count=sample_count if sample_count is not None else base.sample_count,
                files=base.files if files is None else files,
                questions=base.questions if questions is None else questions,
                summaries=base.summaries if summaries is None else summaries,
                controls=base.controls if controls is None else controls,
                reference=base.reference if reference is None else reference,
                inputs=base.inputs,
            )
            write_json_atomically(self._branches.ensure_thread(branch) / CARD_FILE, stored)
        self._publish()
        return self._view(branch, stored)

    def _seed(self, branch: str, kind: Kind = "change", source: str | None = None) -> StoredCard:
        """A draft made of the form's defaults."""
        defaults = self.form(branch, kind, source).get("defaults", {})
        return StoredCard(
            kind=kind,
            source=source,
            conditions=defaults.get("conditions", []),
            change="",
            goal=defaults.get("goal", ""),
            scope=defaults.get("scope", ""),
            max_tries=defaults.get("max_tries", 1),
            first_idea=defaults.get("first_idea"),
            objective=defaults.get("objective"),
            context=defaults.get("context", ""),
            sample_count=defaults.get("sample_count", 1),
            files=[],
            questions=defaults.get("questions", []),
            summaries=defaults.get("summaries", []),
            controls=defaults.get("controls", {}),
            reference=defaults.get("reference"),
            inputs=defaults.get("inputs", {}),
        )

    def edit(self, branch: str, form: DraftEdit) -> OpenCard:
        """The operator's edit: the whole form replaces the draft, or creates it. Refused while a reply runs on the
        branch, which is the agent's turn to write, and while the card is sending."""
        self._branches.require(branch)
        self._check_files(form.files)
        with self._changing:
            if self._replying(branch):
                raise StudioError(
                    ErrorKind.REPLY_RUNNING, "The Studio Agent is replying, so the card is read-only. Wait for it."
                )
            if branch in self._sending:
                raise StudioError(ErrorKind.CARD_RUNNING, "The card is running. Stop it first.")
            stored = StoredCard(**form.model_dump(), refusal=None)
            write_json_atomically(self._branches.ensure_thread(branch) / CARD_FILE, stored)
        self._publish()
        return self._view(branch, stored)

    def cancel(self, branch: str) -> None:
        self._branches.require(branch)
        with self._changing:
            if self._replying(branch):
                raise StudioError(ErrorKind.REPLY_RUNNING, "Wait for the Studio Agent to finish before discarding.")
            if branch in self._sending:
                raise StudioError(ErrorKind.CARD_RUNNING, "The card is running. Stop it first.")
            self._file(branch).unlink(missing_ok=True)
        self._publish()

    def discard(self, branch: str) -> None:
        """Remove the thread and open card of a branch that is gone."""
        with self._changing:
            self._branches.retire(branch)
        self._publish()

    def submit(self, branch: str) -> None:
        """Send the draft in the background: the call returns once the change is under way, and the outcome arrives
        through the publish callback."""
        self._branches.require(branch)
        with self._changing:
            card = self._stored(branch)
            if card is None:
                raise StudioError(ErrorKind.NO_OPEN_CARD, "This branch has no open card to submit.")
            if card.kind not in self._branches.actions(branch):
                raise StudioError(ErrorKind.OPERATION_NOT_OFFERED, f"{card.kind.title()} isn't available on {branch}.")
            if self._replying(branch):
                raise StudioError(
                    ErrorKind.REPLY_RUNNING, "The Studio Agent is replying, so the card is read-only. Wait for it."
                )
            if branch in self._sending:
                raise StudioError(ErrorKind.CARD_RUNNING, f"The card of {branch} is already running.")
            if self._sending:
                raise StudioError(ErrorKind.RUN_ACTIVE, f"A card is running on {next(iter(self._sending))}.")
            if card.refusal is not None:
                card = card.model_copy(update={"refusal": None})
                write_json_atomically(self._file(branch), card)
            self._sending[branch] = datetime.now(UTC)
        threading.Thread(target=self._send, args=(branch, card), name=f"change-{branch}", daemon=True).start()
        self._publish()

    def _send(self, branch: str, card: StoredCard) -> None:
        """Wait for Optimus to finish the change. Success or an accepted failure clears the draft; anything else
        leaves it with the refusal."""
        refusal: Refusal | None = None
        try:
            form = self.form(branch, card.kind, card.source)
            request = build_request(branch, card, form, self._attachments.file)
            self._optimus.call("change" if card.kind == "change" else "optimize", self._project, request)
        except DraftProblems as error:
            refusal = Refusal(
                code="INVALID_REQUEST",
                message=str(error),
                fields=[FieldProblem(field=field, message=message) for field, message in error.problems],
            )
        except StudioError as error:
            if error.optimus is None or error.optimus.code != "FAILED":
                refusal = _refusal_of(error)
        except Exception as error:  # a background thread must not die silently
            logger.exception("The change on %s failed unexpectedly", branch)
            refusal = Refusal(code="INTERNAL", message=str(error))
        with self._changing:
            del self._sending[branch]
            file = self._file(branch)
            if refusal is None:
                file.unlink(missing_ok=True)
            elif file.exists():
                write_json_atomically(file, card.model_copy(update={"refusal": refusal}))
        self._branches.refresh()
        self._publish()

    def accepted(self, branch: str) -> None:
        """Status reports a change or optimize running on `branch`: clear the draft this process sent, so a restart
        cannot send it twice. A run started elsewhere has no local send and leaves the draft alone."""
        with self._changing:
            if branch not in self._sending or not self._file(branch).exists():
                return
            self._file(branch).unlink(missing_ok=True)
        self._publish()

    def stop(self, branch: str) -> None:
        """Ask Optimus to stop its active work. The sending call returns when it has."""
        self._optimus.call("stop", self._project)
