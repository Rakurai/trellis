"""A branch's open card: the change draft the operator and the Studio Agent edit, and the blocking `clo change` that
Submit sends.

The draft is `threads/<id>/card.json`. Sending is held in memory only: a background thread waits for the call, and the
draft is cleared when Optimus accepted the change. Optimus owns every other fact about the running work.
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
from trellis_studio.branches import Branches, RunningView
from trellis_studio.change_request import DraftProblems, build_request
from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.optimus import Optimus

logger = logging.getLogger("trellis_studio")

CARD_FILE = "card.json"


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


class StoredCard(DraftEdit):
    kind: Literal["change"] = "change"
    refusal: Refusal | None = None


class OpenCard(BaseModel):
    kind: Literal["change"]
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

    def running(self) -> RunningView | None:
        """The branch whose card is being sent, if any."""
        for branch, started in self._sending.items():
            return RunningView(branch=branch, started_at=started)
        return None

    def form(self, branch: str) -> dict[str, Any]:
        """Optimus's Form for a change on `branch`."""
        self._branches.require(branch)
        return self._optimus.call("schema", self._project, {"action": "change", "branch": branch})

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
        files: list[FileRef],
        context: str = "",
        sample_count: int | None = None,
        questions: list[dict[str, Any]] | None = None,
        summaries: list[dict[str, Any]] | None = None,
        controls: dict[str, Any] | None = None,
        reference: str | None = None,
    ) -> OpenCard:
        """The agent's draft. A new card starts from the form's defaults; an omitted part of an existing card stays
        as it is. Refusals say what to change."""
        self._branches.require(branch)
        if not change.strip():
            raise CardRefused("A change needs an instruction for the builder. Say what to change.")
        try:
            self._check_files(files)
        except StudioError:
            raise CardRefused("An attachment named in files does not exist. Use an id from the message.") from None
        with self._changing:
            if branch in self._sending:
                raise CardRefused("This branch is sending its card. Wait for it to finish before you change it.")
            previous = self._stored(branch)
            base = previous if previous is not None else self._seed(branch)
            stored = StoredCard(
                change=change.strip(),
                context=context or base.context,
                sample_count=sample_count if sample_count is not None else base.sample_count,
                files=files,
                questions=base.questions if questions is None else questions,
                summaries=base.summaries if summaries is None else summaries,
                controls=base.controls if controls is None else controls,
                reference=base.reference if reference is None else reference,
                inputs=base.inputs,
            )
            write_json_atomically(self._branches.ensure_thread(branch) / CARD_FILE, stored)
        self._publish()
        return self._view(branch, stored)

    def _seed(self, branch: str) -> StoredCard:
        """A draft made of the form's defaults."""
        defaults = self.form(branch).get("defaults", {})
        return StoredCard(
            change="",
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
            stored.change = form.change.strip()
            write_json_atomically(self._branches.ensure_thread(branch) / CARD_FILE, stored)
        self._publish()
        return self._view(branch, stored)

    def cancel(self, branch: str) -> None:
        self._branches.require(branch)
        with self._changing:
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
            form = self._optimus.call("schema", self._project, {"action": "change", "branch": branch})
            request = build_request(branch, card, form, self._attachments.file)
            self._optimus.call("change", self._project, request)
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

    def stop(self, branch: str) -> None:
        """Ask Optimus to stop its active work. The sending call returns when it has."""
        if branch not in self._sending:
            raise StudioError(ErrorKind.NOT_RUNNING, "This branch is not running a card.")
        self._optimus.call("stop", self._project)
