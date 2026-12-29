"""The Studio Agent's operations over the open project: the one place the agent reads or writes anything.

An instance serves one reply on one branch. It runs each call to completion even if the caller is cancelled, so a
stopped reply ends with one whole card write, and it refuses every call once the reply has ended.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from trellis_studio.agent.arguments import (
    ListCardsArguments,
    ReadAttachmentArguments,
    ReadCardArguments,
    ReadFormArguments,
    ReadImageArguments,
    ReadWorkflowArguments,
    WriteCardArguments,
    describe_problems,
)
from trellis_studio.agent.operations import (
    ENDED,
    LIST_CARDS,
    READ_ATTACHMENT,
    READ_CARD,
    READ_FORM,
    READ_IMAGE,
    READ_WORKFLOW,
    WRITE_CARD,
    ImageBlock,
    OperationResult,
    Refusal,
    refused,
)
from trellis_studio.attachments import Attachments
from trellis_studio.branches import Branches
from trellis_studio.errors import StudioError
from trellis_studio.iteration_documents import Exploration, Iteration
from trellis_studio.iteration_files import read_artifact, read_item_file
from trellis_studio.iterations import Iterations
from trellis_studio.open_card import CardRefused, FileRef, OpenCards

logger = logging.getLogger("trellis_studio")

PAGE_CHARACTERS = 50_000
"""The most characters one page of text holds. The next page is one call away."""
_FAILED = "Trellis could not complete this operation because of an internal error. Tell the operator and go on."


def _done(content: dict[str, object], image: ImageBlock | None = None) -> OperationResult:
    return OperationResult(refused=False, content=content, image=image)


def _listed(item: Iteration | Exploration) -> dict[str, object]:
    if isinstance(item, Exploration):
        title = f"Exploration {item.id}"
    else:
        first = (item.request or "").strip().splitlines()
        title = first[0] if first else f"Iteration {item.id}"
    return {"id": item.id, "kind": item.kind, "state": item.state, "title": title}


def _page(name: str, text: str, offset: int | None) -> OperationResult:
    start = offset or 0
    if start > len(text):
        return refused(Refusal.INVALID_INPUT, "The offset is past the end of the text. Ask again with a next_offset.")
    end = start + PAGE_CHARACTERS
    return _done(
        {
            "text": text[start:end],
            "offset": start,
            "next_offset": end if end < len(text) else None,
            "total_characters": len(text),
            **({"name": name} if name else {}),
        }
    )


class StudioOperations:
    def __init__(
        self,
        branch: str,
        branches: Branches,
        iterations: Iterations,
        open_cards: OpenCards,
        attachments: Attachments,
    ) -> None:
        self._branch = branch
        self._branches = branches
        self._iterations = iterations
        self._open_cards = open_cards
        self._attachments = attachments
        self._ended = False
        self._running: set[asyncio.Task[OperationResult]] = set()

    def end(self) -> None:
        self._ended = True

    async def close(self) -> None:
        self.end()
        if self._running:
            await asyncio.wait(set(self._running))

    async def list_cards(self, arguments: object) -> OperationResult:
        return await self._run(LIST_CARDS, arguments, ListCardsArguments, self._list)

    async def read_card(self, arguments: object) -> OperationResult:
        return await self._run(READ_CARD, arguments, ReadCardArguments, self._read_card)

    async def read_workflow(self, arguments: object) -> OperationResult:
        return await self._run(READ_WORKFLOW, arguments, ReadWorkflowArguments, self._read_workflow)

    async def read_image(self, arguments: object) -> OperationResult:
        return await self._run(READ_IMAGE, arguments, ReadImageArguments, self._read_image)

    async def read_attachment(self, arguments: object) -> OperationResult:
        return await self._run(READ_ATTACHMENT, arguments, ReadAttachmentArguments, self._read_attachment)

    async def read_form(self, arguments: object) -> OperationResult:
        return await self._run(READ_FORM, arguments, ReadFormArguments, self._read_form)

    async def write_card(self, arguments: object) -> OperationResult:
        return await self._run(WRITE_CARD, arguments, WriteCardArguments, self._write_card)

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
        except CardRefused as error:
            result = refused(Refusal.REFUSED, str(error))
        except StudioError as error:
            result = refused(Refusal.NOT_FOUND, error.message)
        except Exception as error:
            logger.error("Agent operation %s failed unexpectedly: %s", name, type(error).__name__)
            result = refused(Refusal.UNAVAILABLE, _FAILED)
        outcome = "refused" if result.refused else "ok"
        logger.info("Agent operation %s: %s after %.3fs", name, outcome, time.monotonic() - started)
        return result

    async def _list(self, wanted: ListCardsArguments) -> OperationResult:
        branch = wanted.branch or self._branch
        await asyncio.to_thread(self._branches.require, branch)
        page = await asyncio.to_thread(self._iterations.page, branch, wanted.page)
        listing = [_listed(item) for item in page.items]
        return _done({
            "kind": "cards",
            "branch": branch,
            "cards": listing,
            "has_older": page.next_page is not None,
            "next_page": page.next_page,
            "branches": [item.model_dump(by_alias=True) for item in self._branches.answer.branches],
        })

    async def _read_card(self, wanted: ReadCardArguments) -> OperationResult:
        if wanted.id is None:
            card = await asyncio.to_thread(self._open_cards.view, self._branch)
            if card is None:
                return _done({"kind": "none"})
            return _done({"kind": "open_card", "card": card.model_dump(mode="json")})
        item = await asyncio.to_thread(self._iterations.item, wanted.id)
        return _done({"kind": "card", "card": item.model_dump(mode="json")})

    async def _read_workflow(self, wanted: ReadWorkflowArguments) -> OperationResult:
        identifier = wanted.id
        if identifier is None:
            await asyncio.to_thread(self._branches.require, self._branch)
            identifier = next(b.current for b in self._branches.answer.branches if b.name == self._branch)
        if identifier is None:
            initial = self._branches.answer.initial_artifact
            if initial is None:
                return refused(Refusal.NOT_FOUND, f"{self._branch} has no workflow yet: it has no card.")
            content, _ = await asyncio.to_thread(read_artifact, Path(initial))
        else:
            item = await asyncio.to_thread(self._iterations.item, identifier)
            if isinstance(item, Exploration):
                return refused(Refusal.INVALID_INPUT, f"{identifier} is an exploration. Ask for a try by id.")
            if item.artifact is None:
                return refused(Refusal.NOT_FOUND, f"{identifier} has no workflow yet: Optimus records none for it.")
            content, _ = await asyncio.to_thread(read_item_file, item, item.artifact)
        page = _page("", content.decode(errors="replace"), wanted.offset)
        return page if page.refused else _done({"kind": "workflow", "id": identifier, **page.content})

    async def _read_image(self, wanted: ReadImageArguments) -> OperationResult:
        item = await asyncio.to_thread(self._iterations.item, wanted.id)
        if isinstance(item, Exploration):
            runs = ([item.baseline] if item.baseline is not None else []) + [r for t in item.tries for r in t.runs]
        else:
            runs = item.runs
        files = [str(Path(run.output_dir) / name) for run in runs for sample in run.samples for name in sample.files]
        if not 0 <= wanted.n < len(files):
            return refused(Refusal.NOT_FOUND, f"{wanted.id} has no file number {wanted.n}.")
        path = files[wanted.n]
        content, media_type = await asyncio.to_thread(self._iterations.file, wanted.id, path)
        description: dict[str, object] = {
            "kind": "image",
            "id": wanted.id,
            "n": wanted.n,
            "path": path,
            "media_type": media_type,
            "size_bytes": len(content),
        }
        return _done(description, ImageBlock(content, media_type))

    async def _read_attachment(self, wanted: ReadAttachmentArguments) -> OperationResult:
        view = await asyncio.to_thread(self._attachments.view, wanted.id)
        content = await asyncio.to_thread(self._attachments.file(wanted.id).read_bytes)
        if view.media_type.startswith("image/"):
            description: dict[str, object] = {"kind": "image", **view.model_dump(mode="json")}
            return _done(description, ImageBlock(content, view.media_type))
        page = _page(view.name, content.decode(errors="replace"), wanted.offset)
        return page if page.refused else _done({"kind": "text", **page.content})

    async def _read_form(self, wanted: ReadFormArguments) -> OperationResult:
        await asyncio.to_thread(self._branches.require, self._branch)
        if wanted.action == "integrate" and wanted.source is None:
            return refused(Refusal.INVALID_INPUT, "The integrate form needs the source iteration's id.")
        form = await asyncio.to_thread(self._open_cards.form, self._branch, wanted.action, wanted.source)
        return _done({"kind": "form", "action": wanted.action, "source": wanted.source, "form": form})

    async def _write_card(self, wanted: WriteCardArguments) -> OperationResult:
        files = [FileRef(attachment=f.attachment_id, input=f.input) for f in wanted.files]
        explore: dict[str, Any] = {
            name: value
            for name, value in (
                ("source", wanted.source),
                ("conditions", wanted.conditions),
                ("goal", wanted.goal),
                ("scope", wanted.scope),
                ("max_tries", wanted.max_tries),
                ("first_idea", wanted.first_idea),
                ("objective", wanted.objective),
            )
            if value is not None
        }
        card = await asyncio.to_thread(
            self._open_cards.write,
            self._branch,
            wanted.change,
            files if "files" in wanted.model_fields_set else None,
            wanted.context,
            wanted.sample_count,
            wanted.questions,
            wanted.summaries,
            wanted.controls,
            wanted.reference,
            kind=wanted.kind,
            **explore,
        )
        return _done({"kind": "written", "card": card.model_dump(mode="json")})
