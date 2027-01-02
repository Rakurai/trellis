"""The Studio Agent's operations over one tab: the one place the agent reads or writes anything.

An instance serves one reply on one tab. State comes from a full Studio snapshot, so evidence is whatever the
operator sees. The only write edits this tab's draft, and every call runs to completion even if the caller is
cancelled, so a stopped reply ends with one whole draft write. Every call is refused once the reply has ended.
"""

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from copy import deepcopy
from pathlib import Path
from typing import Any

import jsonpatch
from jsonpointer import JsonPointer, JsonPointerException
from loam.adapter import load, workflow_summary
from loam.media import inference_image
from pydantic import ValidationError

from trellis_studio.agent.arguments import (
    ListChangesArguments,
    ListTabsArguments,
    ReadArtifactArguments,
    ReadAttachmentArguments,
    ReadChangeArguments,
    ReadDraftArguments,
    describe_problems,
)
from trellis_studio.agent.draft_tools import (
    TOOLS,
    Arguments,
    Decision,
    Edits,
    Instruction,
    Seed,
    SetQuestion,
    UseInput,
    WithdrawEdit,
    edit,
    effective_inputs,
    missing_images,
)
from trellis_studio.agent.operations import (
    ASKED,
    ENDED,
    LIST_CHANGES,
    LIST_TABS,
    READ_ARTIFACT,
    READ_ATTACHMENT,
    READ_CHANGE,
    READ_DRAFT,
    FrameCitation,
    ImageBlock,
    OperationResult,
    Refusal,
    asked,
    refused,
)
from trellis_studio.agent.pictures import Picture
from trellis_studio.agent.sampling import Sampling
from trellis_studio.drafts import InheritedCheck, describe, same, wire_controls
from trellis_studio.errors import InvalidAction, StudioError
from trellis_studio.media import Media

logger = logging.getLogger("trellis_studio")

PAGE_CHARACTERS = 6_000
"""The most characters one page of text holds. The next page is one call away."""
LIST_LIMIT = 10
_FAILED = "Trellis could not complete this operation because of an internal error. Tell the operator and go on."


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


def _labels(inputs: dict[str, Any]) -> dict[str, str | list[str]]:
    return {
        name: [Path(ref["path"]).name for ref in binding] if isinstance(binding, list) else Path(binding["path"]).name
        for name, binding in inputs.items()
    }


async def _inspect(project: dict[str, Any], graph: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    """Keep the editable graph intact even when a project adapter or an input is unavailable."""
    result: dict[str, Any] = {}
    try:
        captured = (request.get("review") or {}).get("inputs") or {}
        build = _labels(request.get("inputs", captured) or {})
        overrides = _labels((request.get("execution") or {}).get("inputs") or {})
        if overrides:
            result["render_overrides"] = {
                name: {"build": build.get(name), "render": value} for name, value in overrides.items()
            }
        adapter = await asyncio.to_thread(load, project["adapter"])
        summary = await workflow_summary(
            adapter, project["settings"], graph, request.get("controls") or {}, build | overrides
        )
        if summary:
            result["inspection"] = summary
    except Exception as exc:
        logger.warning("Studio inspection unavailable (%s)", type(exc).__name__)
    return result


async def _artifact_page(
    text: str, offset: int | None, state: dict[str, Any], request: dict[str, Any], **metadata: object
) -> OperationResult:
    page = _page(text, offset)
    if page is None:
        return refused(Refusal.INVALID_INPUT, "The offset is past the end. Ask again with a next_offset.")
    if not offset:
        with suppress(json.JSONDecodeError):
            graph = json.loads(text)
            if page["next_offset"] is None:
                page["workflow"] = graph
                del page["text"]
            if isinstance(graph, dict) and state.get("project"):
                page.update(await _inspect(state["project"], graph, request))
    return _done({**metadata, **page})


def _operation_label(operation: object) -> str:
    # A manual draft may contain incomplete JSON Patch rows.
    if not isinstance(operation, dict):
        return "incomplete operation"
    label = f"{operation.get('op', '?')} {operation.get('path', '?')}"
    if "from" in operation:
        label += f" from {operation['from']}"
    if "value" in operation:
        value = json.dumps(operation["value"], ensure_ascii=False)
        if len(value) <= 48:
            label += f" → {value}"
    return label


def _failure_reason(workflow: object, operation: object, exc: Exception) -> str:
    """Use the submitted pointer rather than exception text, which can contain the entire graph."""
    if not isinstance(operation, dict):
        return "the operation is incomplete."
    if isinstance(exc, jsonpatch.JsonPatchTestFailed):
        return "the tested value differs from the workflow."
    kind = operation.get("op")
    for field in ("from", "path") if kind in ("move", "copy") else ("path",):
        pointer = operation.get(field)
        if not isinstance(pointer, str):
            return f"provide a JSON Pointer for {field}."
        try:
            target = JsonPointer(pointer)
        except JsonPointerException:
            return f"provide a valid JSON Pointer for {field}."
        parent = workflow
        for depth, part in enumerate(target.parts, 1):
            if not isinstance(parent, dict | list):
                return f"{JsonPointer.from_parts(target.parts[: depth - 1]).path} is not an object or array."
            try:
                parent = target.walk(parent, part)
            except JsonPointerException:
                missing = JsonPointer.from_parts(target.parts[:depth]).path
                if isinstance(parent, list):
                    return f"{missing} is not a valid array index here (length {len(parent)})."
                if field == "from":
                    return f"source {missing} does not exist."
                if depth < len(target.parts):
                    return f"the parent {missing} does not exist. Add the complete object at {missing} first."
                if kind not in ("add", "move", "copy"):
                    return f"the target {missing} does not exist."
                break
    return "the operation does not fit the workflow at this point."


def _apply(workflow: Any, operations: Sequence[Any], first: int = 0) -> Any:
    """Apply operations one at a time on a copy, naming the first that cannot apply by its draft edit index."""
    # A later operation can modify a value inserted by an earlier one. Keep saved operations intact.
    for i, operation in enumerate(deepcopy(operations), first):
        try:
            workflow = jsonpatch.apply_patch(workflow, [operation], in_place=True)
        except (jsonpatch.JsonPatchException, JsonPointerException) as exc:
            target = operation.get("path", "?") if isinstance(operation, dict) else "?"
            raise ValueError(
                f"Fix: source.edits.{i} ({target}) cannot apply: {_failure_reason(workflow, operation, exc)} "
                "Check the workflow with read_artifact without an ID."
            ) from exc
    return workflow


def _seed_warning(parent: Any, final: Any, controls: dict[str, Any]) -> str | None:
    """A different control start is valid unless an edit also changes the underlying seed."""
    for row in wire_controls(controls).get("randomness") or []:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str) or type(row.get("start")) is not int:
            continue
        with suppress(JsonPointerException):
            pointer = JsonPointer(row["path"])
            before = pointer.resolve(parent)
            value = pointer.resolve(final)
            if type(value) is int and before != value and row["start"] != value:
                return (
                    f"Saved but not ready. Edits set {row['path']} to {value}, but its start is {row['start']}. "
                    "Use draft_seed with a matching start or withdraw_edit on your conflicting operation. "
                    "Ask before altering operator edits."
                )
    return None


def _report_files(result: dict[str, object], before: dict[str, Any], after: dict[str, Any]) -> None:
    """Effective files from the saved drafts, so the account never depends on what was said about them."""
    was, now = effective_inputs(before), effective_inputs(after)
    files = {
        name: {"before": was.get(name), "after": now.get(name)} for name in now if was.get(name) != now.get(name)
    }
    if files:
        result["files"] = files
    covered = [name for name in files if now[name]["render_override"]]
    if covered:
        result["warning"] = (
            f"A render override still governs renders of {', '.join(covered)}. "
            "This changed only the build input. The operator can clear the override in Files."
        )


def _receipt(
    before: dict[str, Any], after: dict[str, Any], wanted: Arguments, workflow_changed: bool | None, warning: str | None
) -> OperationResult:
    previous, current = before["source"], after["source"]
    result: dict[str, object] = {
        "saved": describe(before, after),
        "parent": after.get("parent"),
        "inputs": list(after.get("inputs", {})),
        "source": current["kind"],
        "operations": len(current.get("edits") or []),
        "summary": after.get("summary"),
    }
    if warning:
        result["warning"] = warning
    if workflow_changed is not None:
        result["workflow_changed"] = workflow_changed
        if not workflow_changed:
            result["effect"] = "No workflow values changed. Seed and other settings are separate."
    if isinstance(wanted, UseInput):
        _report_files(result, before, after)
    prior = previous.get("edits") or []
    if isinstance(wanted, WithdrawEdit):
        result["removed"] = f"Removed exact edit {wanted.index}: {_operation_label(prior[wanted.index])}"
    elif current["kind"] != previous["kind"]:
        if prior:
            labels = [_operation_label(op) for op in prior[:3]]
            if len(prior) > len(labels):
                labels.append(f"{len(prior) - len(labels)} more")
            noun = "edit" if len(prior) == 1 else "edits"
            result["removed"] = f"Removed {len(prior)} exact {noun}: " + "; ".join(labels)
        elif instruction := (previous.get("instruction") or "").strip():
            excerpt = instruction if len(instruction) <= 100 else instruction[:100] + "…"
            result["removed"] = f"Removed builder instruction: {excerpt}"
    return _done(result)


def _outputs(change: dict[str, Any]) -> dict[str, str]:
    # Runs are newest first. Number images in creation order so later runs append labels.
    paths = [o["path"] for r in reversed(change.get("runs", [])) for o in r["outputs"]]
    return {f"{change['id']}/{i}": path for i, path in enumerate(paths, 1)}


def _summary(change: dict[str, Any]) -> dict[str, Any]:
    images = _outputs(change)
    return dict(
        id=change["id"],
        title=change.get("summary") or change.get("submission", {}).get("source", {}).get("instruction", "")[:100],
        status=change.get("outcome") or change.get("phase") or "pending",
        images=len(images),
        labels=list(images)[:10],
        answers=sum(a.get("value") is not None for o in change.get("observations", []) for a in o["answers"]),
    )


def _part(change: dict[str, Any], part: str) -> dict[str, Any]:
    if part == "answers":
        return dict(questions=change["combined"])
    if part == "diagnostics":
        return {
            r["id"]: r["diagnostics"] for r in [change, *change["runs"], *change["observations"]] if r["diagnostics"]
        }
    if part == "files":
        return dict(
            artifact=change.get("artifact"),
            outputs=_outputs(change),
            companions=change["companions"],
            inputs=change["submission"].get("inputs"),
        )
    if part == "diff":
        return dict(diff=change["diff"], corrections=change["corrections"])
    return dict(
        _summary(change),
        parent=change["parent"],
        controls=change["effective_controls"],
        eligible=change["eligible"],
        runs=[dict(id=r["id"], status=r.get("outcome"), counts=r["counts"]) for r in change["runs"]],
    )


class StudioOperations:
    def __init__(
        self,
        tab: str,
        snapshot: Callable[[], dict[str, Any]],
        save: Callable[[dict[str, Any], str | None, int | None], None],
        read: Callable[[str], tuple[bytes, str]],
        uploads: Callable[[], dict[str, str]] = dict,
        *,
        media: Media | None = None,
        resolve_file: Callable[[str], Path] | None = None,
        assignment: Callable[[str, bool], None] | None = None,
    ) -> None:
        self._assignment = assignment
        self._pending_inputs: set[str] = set()
        self._media = media
        self._resolve_file = resolve_file
        self._sampling = Sampling()
        self._reads: set[asyncio.Task[OperationResult]] = set()
        self._tab = tab
        self._snapshot = snapshot
        self._save = save
        self._read = read
        self._uploads = uploads
        self._ended = False
        self.stale_choice = False
        self.question: str | None = None
        self.on_question: Callable[[], None] | None = None
        self._readable: set[str] = set()
        self._images: dict[str, str] = {}
        self._sent_images: dict[str, bytes] = {}
        self._seen: dict[str, Any] = {}
        self._parent: str | None = None
        self._running: set[asyncio.Task[OperationResult]] = set()

    @property
    def citations(self) -> tuple[FrameCitation, ...]:
        return tuple(self._sampling.citations)

    def end(self) -> None:
        self._ended = True
        for task in self._reads:
            task.cancel()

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

    def source_key(self) -> str:
        """A consent question survives unrelated settings edits, never a different draft, parent or source."""
        draft = self._snapshot()["agent_draft"]
        target = [self._tab, draft.get("draft_id"), draft.get("parent"), draft.get("source")]
        return hashlib.sha256(json.dumps(target, sort_keys=True).encode()).hexdigest()

    def briefing(self, attachments: dict[str, str], pictures: Sequence[Picture] = ()) -> dict[str, Any]:
        state = self._snapshot()
        self._seen = state["agent_draft"]
        self._parent = self._seen.get("parent")
        self._images = dict(attachments)
        selected = {f"p{i}": p for i, p in enumerate(pictures, 1)}
        self._images.update({label: p.path for label, p in selected.items()})
        for change in state.get("changes", []):
            self._images.update(_outputs(change))
        self._readable = set(self._images.values())
        tab: dict[str, Any] = next((t for t in state.get("tabs", []) if t["id"] == self._tab), {})
        tip = self._find(state, tab.get("tip") or "")
        return dict(
            draft=self._visible(),
            attachments=list(attachments),
            movies="Use read_attachment with time_seconds for up to four sampled instants. No motion or audio claims.",
            pictures={label: p.label for label, p in selected.items()},
            description=state.get("description", {}),
            tip=_summary(tip) if tip else None,
            optimus=state.get("optimus") is not None,
        )

    def _visible(self) -> dict[str, Any]:
        visible = {
            k: v
            for k, v in self._seen.items()
            if k not in ("draft_id", "revision", "review", "confirmed", "reviewed_source", "prepare_source")
        }

        if self._seen.get("review"):
            controls = self._seen["review"].get("controls") or {}
            if "slots" in controls:
                visible.update(slots=controls["slots"], missing_inputs=missing_images(self._seen))
            else:
                visible["missing_images"] = missing_images(self._seen)
            visible["input_files"] = effective_inputs(self._seen)
        elif used := {
            name: file
            for name, file in effective_inputs(self._seen).items()
            if file["build"] or file["render_override"]
        }:
            visible["input_files"] = used
        return visible

    async def edit(self, name: str, arguments: object) -> OperationResult:
        return await self._run(name, arguments, TOOLS[name], self._edit)

    async def _run[A](
        self, name: str, arguments: object, model: type[A], body: Callable[[A], Awaitable[OperationResult]]
    ) -> OperationResult:
        if self._ended:
            logger.info("Agent operation %s: refused (reply ended)", name)
            return refused(Refusal.UNAVAILABLE, ASKED if self.question else ENDED)
        task = asyncio.create_task(self._execute(name, arguments, model, body))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        if name == READ_ATTACHMENT:
            self._reads.add(task)
            task.add_done_callback(self._reads.discard)
            try:
                return await task
            except asyncio.CancelledError:
                if self._ended:
                    return refused(Refusal.UNAVAILABLE, ENDED)
                raise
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
        # Capture malformed file labels too. These can fail before UseInput is constructed.
        if name == "use_input" and self._assignment and isinstance(arguments, dict):
            binding = arguments.get("name")
            if isinstance(binding, str) and binding.strip() and self._seen == self._snapshot()["agent_draft"]:
                if self._seen.get("draft_id"):
                    self._assignment(binding, result.refused)
                elif result.refused:
                    self._pending_inputs.add(binding)
        if result.decision is not None and self.question is None:
            # The first question stays and closes admission now. Calls already admitted still finish.
            self.question = result.decision
            self._ended = True
            if self.on_question is not None:
                self.on_question()
        outcome = "refused" if result.refused else "ok"
        logger.info("Agent operation %s: %s after %.3fs", name, outcome, time.monotonic() - started)
        return result

    def _moved(self, state: dict[str, Any]) -> OperationResult | None:
        """A refusal once a refresh has moved the draft off the basis this reply started on."""
        if state["agent_draft"].get("parent") != self._parent:
            return refused(Refusal.REFUSED, "Stale: the draft's basis changed after this message was sent.")
        return None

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
        text = json.dumps(_part(change, wanted.part))
        page = _page(text, wanted.offset)
        if page is None:
            return refused(Refusal.INVALID_INPUT, "The offset is past the end. Ask again with a next_offset.")
        return _done({"kind": "change", "id": wanted.id, "has_artifact": change.get("artifact_present", False), **page})

    def _parent_workflow(self, state: dict[str, Any]) -> Any:
        parent = self._find(state, state["agent_draft"].get("parent") or "")
        if not state["agent_draft"].get("parent"):
            raise ValueError("Fix: No parent workflow. Use draft_instruction to start a workflow.")
        if not parent or not parent.get("artifact"):
            raise ValueError("Fix: The draft parent has no recorded workflow to edit. Use draft_instruction instead.")
        try:
            content, _ = self._read(parent["artifact"])
            return json.loads(content)
        except (OSError, ValueError, StudioError) as exc:
            raise ValueError("The draft parent's workflow is unavailable.") from exc

    def _workflow(self, state: dict[str, Any], source: dict[str, Any]) -> str:
        """Replay on a disposable copy of the draft parent, which can differ from the tab tip on retry."""
        workflow = _apply(self._parent_workflow(state), source.get("edits") or [])
        return json.dumps(workflow, separators=(",", ":"), ensure_ascii=False)

    def _edit_effects(
        self, state: dict[str, Any], patch: dict[str, Any], wanted: Arguments
    ) -> tuple[bool | None, str | None]:
        """Compare this batch with the previous draft, and the complete patch with its parent."""
        draft = state["agent_draft"]
        operations = patch.get("source", draft["source"]).get("edits") or []
        parent = self._parent_workflow(state)
        changed = None
        if isinstance(wanted, Edits):
            split = len(operations) - len(wanted.ops)
            prior = _apply(deepcopy(parent), operations[:split])
            final = _apply(deepcopy(prior), operations[split:], split)
            changed = not same(prior, final)
        else:
            final = _apply(deepcopy(parent), operations)
        return changed, _seed_warning(parent, final, patch.get("controls", draft.get("controls") or {}))

    async def _read_capture(self, state: dict[str, Any], offset: int | None) -> OperationResult:
        """The reviewed capture of an import or publication, with the actual diff of a publication."""
        draft = state["agent_draft"]
        review = draft.get("review") or {}
        try:
            content, _ = await asyncio.to_thread(self._read, review["artifact"])
        except (KeyError, OSError, ValueError, StudioError):
            return refused(Refusal.NOT_FOUND, "The reviewed capture is unavailable.")
        diff = {"diff": review.get("diff", [])} if draft["source"]["kind"] == "candidate" and not offset else {}
        return await _artifact_page(
            content.decode(errors="replace"), offset, state, draft, kind="draft_artifact", **diff
        )

    async def _read_artifact(self, wanted: ReadArtifactArguments) -> OperationResult:
        state = await self._state()
        if wanted.id is None:
            if moved := self._moved(state):
                return moved
            draft = state["agent_draft"]
            if draft["source"].get("kind") in ("import", "candidate"):
                return await self._read_capture(state, wanted.offset)
            try:
                text = await asyncio.to_thread(self._workflow, state, state["agent_draft"]["source"])
            except ValueError as exc:
                return refused(Refusal.INVALID_INPUT, str(exc))
            return await _artifact_page(text, wanted.offset, state, draft, kind="draft_artifact")
        change = self._find(state, wanted.id)
        if change is None:
            return refused(Refusal.NOT_FOUND, f"There is no change {wanted.id}. Ask list_changes for the ids.")
        path = change.get("artifact")
        if not path:
            return refused(Refusal.NOT_FOUND, f"{wanted.id} has no artifact text to read.")
        try:
            content, _ = await asyncio.to_thread(self._read, path)
        except (OSError, ValueError):
            return refused(Refusal.NOT_FOUND, "The reported artifact is unavailable.")
        request = {**(change.get("submission") or {}), "controls": change.get("effective_controls")}
        return await _artifact_page(
            content.decode(errors="replace"), wanted.offset, state, request, kind="artifact", id=wanted.id
        )

    async def _read_attachment(self, wanted: ReadAttachmentArguments) -> OperationResult:
        path = self._images.get(wanted.path, wanted.path)
        if path not in self._readable and not any(
            path in c.get("paths", {}) for c in self._snapshot().get("changes", [])
        ):
            return refused(Refusal.NOT_FOUND, "Ask the operator to attach or select the file for inspection.")
        try:
            if wanted.offset is not None and wanted.time_seconds is not None:
                return refused(Refusal.INVALID_INPUT, "Choose text offset or frame time, never both.")
            if self._media and self._resolve_file:
                file = await asyncio.to_thread(self._resolve_file, path)
                facts = await self._media.inspect(file)
                if facts.kind == "video":
                    return await self._sampling.read(self._media, file, path, facts, wanted)
            if wanted.time_seconds is not None:
                return refused(Refusal.INVALID_INPUT, "Frame time applies only to a movie.")
            content, media_type = await asyncio.to_thread(self._read, path)
        except (OSError, ValueError, KeyError, StudioError) as error:
            logger.info("Agent read refused: %s", type(error).__name__)
            return refused(
                Refusal.NOT_FOUND, "That path is not a file the operator has provided or the project reported."
            )
        if media_type.startswith("image/"):
            fingerprint = hashlib.sha256(content).digest()
            if self._sent_images.get(path) == fingerprint:
                return _done({"path": wanted.path, "message": "Unchanged image already shown in this reply."})
            try:
                content, media_type = await asyncio.to_thread(inference_image, content, media_type)
            except ValueError as exc:
                return refused(Refusal.INVALID_INPUT, f"Fix: {exc} Read a static PNG instead.")
            self._sent_images[path] = fingerprint
            description: dict[str, object] = {
                "kind": "image",
                "path": wanted.path,
                "media_type": media_type,
                "size_bytes": len(content),
            }
            return _done(description, ImageBlock(content, media_type))
        if media_type.startswith("video/") or b"\x00" in content:
            return refused(Refusal.UNAVAILABLE, "Binary contents cannot be inspected as text.")
        try:
            page = _page(content.decode(), wanted.offset)
        except UnicodeError:
            return refused(Refusal.UNAVAILABLE, "Binary contents cannot be inspected as text.")
        if page is None:
            return refused(Refusal.INVALID_INPUT, "The offset is past the end. Ask again with a next_offset.")
        return _done({"kind": "text", "path": wanted.path, "media_type": media_type, **page})

    async def _read_draft(self, wanted: ReadDraftArguments) -> OperationResult:
        result: dict[str, object] = {}
        if (start := wanted.uploads_from) is not None:
            uploads = await asyncio.to_thread(self._uploads)
            end = start + LIST_LIMIT
            page = dict(sorted(uploads.items())[start:end])
            self._images.update(page)
            result["uploads"] = {label: Path(path).name for label, path in page.items()}
            result["next_offset"] = end if end < len(uploads) else None
        state = self._snapshot()
        if moved := self._moved(state):
            return moved
        current = state["agent_draft"]
        if any(self._seen.get(key) != current.get(key) for key in ("draft_id", "source")):
            self.stale_choice = True
        self._seen = current
        result["draft"] = self._visible()
        return _done(result)

    async def _edit(self, wanted: Arguments) -> OperationResult:
        state = self._snapshot()
        if moved := self._moved(state):
            return moved
        if self._seen != state["agent_draft"]:
            return refused(Refusal.REFUSED, "Stale: the draft changed.")
        try:
            draft = state["agent_draft"]
            if self.stale_choice and isinstance(wanted, (Instruction, Edits)):
                wanted = wanted.model_copy(update={"replace_source": None})
            patch = edit(wanted, draft, state, self._images)
            if self._media and self._resolve_file and isinstance(wanted, (SetQuestion, UseInput)):
                if isinstance(wanted, SetQuestion):
                    label = wanted.parameters.get("reference")
                    path = self._images.get(label) if isinstance(label, str) else None
                    expected: str | None = "image"
                else:
                    path = patch["inputs"][wanted.name]["path"]
                    controls = (draft.get("review") or {}).get("controls") or draft.get("controls") or {}
                    slots = {s["binding"]: s["kind"] for s in controls.get("slots", [])}
                    expected = slots.get(wanted.name, "image" if draft.get("review") else None)
                if path:
                    file = await asyncio.to_thread(self._resolve_file, path)
                    facts = await self._media.inspect(file)
                    if facts.issue or facts.kind not in {"video", "image"} or (expected and facts.kind != expected):
                        raise ValueError(facts.reason or f"Choose a compatible {expected} file.")
                    if facts.kind == "video" and facts.has_audio:
                        raise ValueError("Choose a silent video. Workflow inputs cannot preserve sound.")
                    if draft != self._snapshot()["agent_draft"]:
                        return refused(Refusal.REFUSED, "Stale: the draft changed.")
            changed = warning = None
            if isinstance(wanted, (Edits, WithdrawEdit)) or (isinstance(wanted, Seed) and draft["source"].get("edits")):
                try:
                    changed, warning = await asyncio.to_thread(self._edit_effects, state, patch, wanted)
                except ValueError as exc:
                    if not isinstance(wanted, Seed):
                        raise
                    warning = f"Seed control saved. Cannot verify pending edits. {exc}"
                if draft != self._snapshot()["agent_draft"]:
                    return refused(Refusal.REFUSED, "Stale: the draft changed.")
            self._save(patch, draft.get("draft_id"), draft.get("revision"))
        except InheritedCheck as exc:
            return refused(Refusal.INVALID_INPUT, f"Fix: {exc}")
        except InvalidAction as exc:
            return refused(Refusal.REFUSED, f"Stale: {exc}")
        except ValidationError:
            raise
        except Decision as exc:
            return asked(str(exc))
        except ValueError as exc:
            return refused(Refusal.INVALID_INPUT, str(exc))
        self._seen = self._snapshot()["agent_draft"]
        # Refusal can precede the first edit of this reply. Never create a draft for a refusal.
        if self._assignment and self._pending_inputs:
            for name in self._pending_inputs:
                if not isinstance(wanted, UseInput) or name != wanted.name:
                    self._assignment(name, True)
            self._pending_inputs.clear()
        return _receipt(draft, self._seen, wanted, changed, warning)
