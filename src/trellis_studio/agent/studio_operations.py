"""The Studio Agent's operations over one tab: the one place the agent reads or writes anything.

An instance serves one reply on one tab. State comes from a full Studio snapshot, so evidence is whatever the
operator sees. The only write edits this tab's draft, and every call runs to completion even if the caller is
cancelled, so a stopped reply ends with one whole draft write. Every call is refused once the reply has ended.
"""

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import ValidationError

from trellis_studio.agent.arguments import (
    ListChangesArguments,
    ListTabsArguments,
    ReadArtifactArguments,
    ReadAttachmentArguments,
    ReadChangeArguments,
    ReadDraftArguments,
    WriteDraftArguments,
    describe_problems,
)
from trellis_studio.agent.operations import (
    ENDED,
    LIST_CHANGES,
    LIST_TABS,
    READ_ARTIFACT,
    READ_ATTACHMENT,
    READ_CHANGE,
    READ_DRAFT,
    WRITE_DRAFT,
    ImageBlock,
    OperationResult,
    Refusal,
    refused,
)
from trellis_studio.errors import InvalidAction

logger = logging.getLogger("trellis_studio")

PAGE_CHARACTERS = 50_000
"""The most characters one page of text holds. The next page is one call away."""
LIST_LIMIT = 20
_FAILED = "Trellis could not complete this operation because of an internal error. Tell the operator and go on."
_HEAVY = ("runs", "observations", "combined", "artifact_text", "effective_controls")
_WRITABLE = (
    "source",
    "parent",
    "references",
    "context",
    "inputs",
    "controls",
    "rubric",
    "summary",
    "execution",
    "limits",
)
_AGENT_SOURCES = ("instruction", "edits")


def _done(content: dict[str, object], image: ImageBlock | None = None) -> OperationResult:
    return OperationResult(refused=False, content=content, image=image)


def _page(text: str, offset: int | None) -> dict[str, object] | None:
    start = offset or 0
    if start > len(text):
        return None
    end = start + PAGE_CHARACTERS
    return {
        "text": text[start:end],
        "offset": start,
        "next_offset": end if end < len(text) else None,
        "total_characters": len(text),
    }


def _summary(change: dict[str, Any]) -> dict[str, Any]:
    brief = {key: value for key, value in change.items() if key not in _HEAVY}
    brief["run_count"] = len(change.get("runs") or [])
    brief["observation_count"] = len(change.get("observations") or [])
    return brief


def _dropped(current: Any, new: Any) -> bool:
    """True when `new` discards something deliberate that `current` holds."""
    if not current:
        return False
    if isinstance(current, list):
        return not isinstance(new, list) or any(item not in new for item in current)
    if isinstance(current, dict):
        return not isinstance(new, dict) or any(key not in new for key in current)
    return not new


class StudioOperations:
    def __init__(
        self,
        tab: str,
        snapshot: Callable[[], dict[str, Any]],
        save: Callable[[dict[str, Any], str | None, int | None], None],
        read: Callable[[str], tuple[bytes, str]],
    ) -> None:
        self._tab = tab
        self._snapshot = snapshot
        self._save = save
        self._read = read
        self._ended = False
        self._running: set[asyncio.Task[OperationResult]] = set()

    def end(self) -> None:
        self._ended = True

    async def close(self) -> None:
        self.end()
        if self._running:
            await asyncio.wait(set(self._running))

    async def list_tabs(self, arguments: object) -> OperationResult:
        return await self._run(LIST_TABS, arguments, ListTabsArguments, self._list_tabs)

    async def list_changes(self, arguments: object) -> OperationResult:
        return await self._run(LIST_CHANGES, arguments, ListChangesArguments, self._list_changes)

    async def read_change(self, arguments: object) -> OperationResult:
        return await self._run(READ_CHANGE, arguments, ReadChangeArguments, self._read_change)

    async def read_artifact(self, arguments: object) -> OperationResult:
        return await self._run(READ_ARTIFACT, arguments, ReadArtifactArguments, self._read_artifact)

    async def read_attachment(self, arguments: object) -> OperationResult:
        return await self._run(READ_ATTACHMENT, arguments, ReadAttachmentArguments, self._read_attachment)

    async def read_draft(self, arguments: object) -> OperationResult:
        return await self._run(READ_DRAFT, arguments, ReadDraftArguments, self._read_draft)

    async def write_draft(self, arguments: object) -> OperationResult:
        return await self._run(WRITE_DRAFT, arguments, WriteDraftArguments, self._write_draft)

    async def _run[A](
        self, name: str, arguments: object, model: type[A], body: Callable[[A], Awaitable[OperationResult]]
    ) -> OperationResult:
        if self._ended:
            logger.info("Agent operation %s: refused (reply ended)", name)
            return refused(Refusal.UNAVAILABLE, ENDED)
        task = asyncio.create_task(self._execute(name, arguments, model, body))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        return await asyncio.shield(task)

    async def _execute[A](
        self, name: str, arguments: object, model: type[A], body: Callable[[A], Awaitable[OperationResult]]
    ) -> OperationResult:
        started = time.monotonic()
        try:
            parsed = model.model_validate(arguments)  # type: ignore[attr-defined]  # every model is a pydantic model
            result = await body(parsed)
        except ValidationError as error:
            result = refused(Refusal.INVALID_INPUT, describe_problems(error))
        except Exception as error:
            logger.error("Agent operation %s failed unexpectedly: %s", name, type(error).__name__)
            result = refused(Refusal.UNAVAILABLE, _FAILED)
        outcome = "refused" if result.refused else "ok"
        logger.info("Agent operation %s: %s after %.3fs", name, outcome, time.monotonic() - started)
        return result

    async def _state(self) -> dict[str, Any]:
        return self._snapshot()  # on the event loop, so a read and its write see one consistent draft

    def _find(self, state: dict[str, Any], identifier: str) -> dict[str, Any] | None:
        return next((c for c in state.get("changes") or [] if c.get("id") == identifier), None)

    async def _list_tabs(self, wanted: ListTabsArguments) -> OperationResult:
        state = await self._state()
        tabs = [
            {
                "id": tab.get("id"),
                "title": tab.get("title"),
                "tip": tab.get("tip"),
                "pending": tab.get("pending"),
                "has_draft": tab.get("draft") is not None,
                "this_conversation": tab.get("id") == self._tab,
            }
            for tab in state.get("tabs") or []
        ]
        return _done({"kind": "tabs", "tabs": tabs, "active": state.get("active"), "this_tab": self._tab})

    async def _list_changes(self, wanted: ListChangesArguments) -> OperationResult:
        state = await self._state()
        changes = state.get("changes") or []
        start = (wanted.page - 1) * LIST_LIMIT
        end = start + LIST_LIMIT
        return _done(
            {
                "kind": "changes",
                "changes": [_summary(c) for c in changes[start:end]],
                "has_older": end < len(changes),
                "next_page": wanted.page + 1 if end < len(changes) else None,
            }
        )

    async def _read_change(self, wanted: ReadChangeArguments) -> OperationResult:
        change = self._find(await self._state(), wanted.id)
        if change is None:
            return refused(Refusal.NOT_FOUND, f"There is no change {wanted.id}. Ask list_changes for the ids.")
        text = json.dumps({key: value for key, value in change.items() if key != "artifact_text"}, indent=1)
        page = _page(text, wanted.offset)
        if page is None:
            return refused(Refusal.INVALID_INPUT, "The offset is past the end. Ask again with a next_offset.")
        return _done(
            {"kind": "change", "id": wanted.id, "has_artifact": change.get("artifact_text") is not None, **page}
        )

    async def _read_artifact(self, wanted: ReadArtifactArguments) -> OperationResult:
        change = self._find(await self._state(), wanted.id)
        if change is None:
            return refused(Refusal.NOT_FOUND, f"There is no change {wanted.id}. Ask list_changes for the ids.")
        path = change.get("artifact")
        if not path:
            return refused(Refusal.NOT_FOUND, f"{wanted.id} has no artifact text to read.")
        try:
            content, _ = await asyncio.to_thread(self._read, path)
        except (OSError, ValueError):
            return refused(Refusal.NOT_FOUND, "The reported artifact is unavailable.")
        page = _page(content.decode(errors="replace"), wanted.offset)
        if page is None:
            return refused(Refusal.INVALID_INPUT, "The offset is past the end. Ask again with a next_offset.")
        return _done({"kind": "artifact", "id": wanted.id, **page})

    async def _read_attachment(self, wanted: ReadAttachmentArguments) -> OperationResult:
        try:
            content, media_type = await asyncio.to_thread(self._read, wanted.path)
        except (OSError, ValueError, KeyError, PermissionError) as error:
            logger.info("Agent read refused: %s", type(error).__name__)
            return refused(
                Refusal.NOT_FOUND, "That path is not a file the operator has provided or the project reported."
            )
        if media_type.startswith("image/"):
            description: dict[str, object] = {
                "kind": "image",
                "path": wanted.path,
                "media_type": media_type,
                "size_bytes": len(content),
            }
            return _done(description, ImageBlock(content, media_type))
        page = _page(content.decode(errors="replace"), wanted.offset)
        if page is None:
            return refused(Refusal.INVALID_INPUT, "The offset is past the end. Ask again with a next_offset.")
        return _done({"kind": "text", "path": wanted.path, "media_type": media_type, **page})

    async def _read_draft(self, wanted: ReadDraftArguments) -> OperationResult:
        state = await self._state()
        return _done({"kind": "draft", "tab": self._tab, "draft": state.get("agent_draft")})

    async def _write_draft(self, wanted: WriteDraftArguments) -> OperationResult:
        edit = wanted.draft
        unknown = sorted(set(edit) - set(_WRITABLE))
        if unknown:
            return refused(
                Refusal.INVALID_INPUT,
                f"These fields are not yours to write: {', '.join(unknown)}. Write only {', '.join(_WRITABLE)}.",
            )
        if not edit:
            return refused(Refusal.INVALID_INPUT, "The draft has no fields to write.")
        state = await self._state()
        current = state.get("agent_draft")
        if not isinstance(current, dict):
            return refused(Refusal.UNAVAILABLE, "This tab has no draft the agent can edit. Tell the operator.")
        if "parent" in edit and edit["parent"] != current.get("parent"):
            return refused(Refusal.REFUSED, "The operator chooses the basis. Keep this tab's parent unchanged.")
        if "source" in edit and current.get("review"):
            return refused(Refusal.REFUSED, "Do not replace a reviewed capture. Suggest a separate change instead.")
        if "source" in edit:
            old, new = current.get("source") or {}, edit["source"]
            kind = new.get("kind") if isinstance(new, dict) else None
            if kind not in _AGENT_SOURCES:
                return refused(Refusal.INVALID_INPUT, "The source must be an instruction or an edits source.")
            if old.get("kind") not in (None, *_AGENT_SOURCES):
                return refused(Refusal.REFUSED, "The operator chose this source; the agent cannot replace it.")
        for field in ("context", "references", "inputs"):
            if field in edit and _dropped(current.get(field), edit[field]):
                return refused(
                    Refusal.REFUSED,
                    f"The operator's {field} would be lost. Write {field} with everything read_draft shows, plus "
                    "any additions.",
                )
        try:
            # No await between the read above and this write, so the revision shown is the one compared.
            self._save(edit, current.get("draft_id"), current.get("revision"))
        except InvalidAction as error:
            return refused(
                Refusal.REFUSED, f"{error} Read the draft again with read_draft and repeat any change still needed."
            )
        saved = (await self._state()).get("agent_draft")
        return _done({"kind": "written", "tab": self._tab, "draft": saved})
