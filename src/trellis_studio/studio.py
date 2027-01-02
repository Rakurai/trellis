"""An open Studio, its private state and its independent Loam reader."""

import asyncio
import mimetypes
import uuid
from pathlib import Path
from typing import Any

import httpx
from loam.client import Client, Refused
from loam.media import still_type, text_file
from loam.reader import Reader

from trellis_studio.activity import Feed
from trellis_studio.agent.pictures import resolve
from trellis_studio.agent.runtime import AgentRuntime
from trellis_studio.agent.studio_operations import StudioOperations
from trellis_studio.api import Send
from trellis_studio.attachments import Attachments
from trellis_studio.bindings import lock_sample
from trellis_studio.comfyui import STUDIO_LOCK_SECONDS, ComfyUI, studio_lock
from trellis_studio.drafts import Drafts, effective, execution, protect, same, unresolved_search
from trellis_studio.errors import InvalidAction
from trellis_studio.evaluations import Evaluations
from trellis_studio.evidence import evidence, file_paths, mark_interruptions
from trellis_studio.library import Library
from trellis_studio.media import Media
from trellis_studio.searches import Searches
from trellis_studio.settings import Settings
from trellis_studio.tabs import IndexProblem, Tabs
from trellis_studio.thread import Thread
from trellis_studio.workspaces import Workspaces

Json = dict[str, Any]


class Studio:
    def __init__(self, path: Path, client: Client, agent: AgentRuntime | None, settings: Settings) -> None:
        reader = Reader(path)
        self.root: Path = reader.root
        self.project = str(self.root)
        self.evaluations = Evaluations(self.root)
        private = self.root / ".trellis"
        private.mkdir(exist_ok=True)
        self.lock = studio_lock(self.root)
        self.lock.acquire(timeout=STUDIO_LOCK_SECONDS)
        self.feed = Feed()
        self.client = client
        self.agent = agent
        self.searches = Searches(self.root, settings.clo)
        self.adapter = reader.project.adapter
        self.media = Media(self.adapter)
        self.closed = False
        self.refresh_lock = asyncio.Lock()
        try:
            self.tabs = Tabs(private)
        except BaseException:
            self.lock.release()
            raise
        self.workspaces = Workspaces(self.root, reader.project.settings)
        self.attachments = Attachments(self.root)
        self.drafts = Drafts(self.root, self.tabs, self.workspaces, client)
        self.comfyui = ComfyUI(self.root, client, settings.comfyui)
        self.library = Library(self.project, client)
        self.threads: dict[str, Thread] = {}
        self.snapshot: Json = {}
        self.allowed: set[str] = set()

    def file(self, path: str) -> Path:
        if path in self.allowed:
            target = self.root / path
            if target.resolve() != target:
                raise InvalidAction("The selected file contains a linked path.")
            return target
        candidate = self.root / path
        if (
            candidate.parent.parent == self.root / ".trellis" / "attachments"
            and self.attachments.file(candidate.parent.name) == candidate
        ):
            return candidate
        if path.isalnum() or path.startswith("comfy/input/"):
            return self.attachments.file(path)
        raise InvalidAction("No such file in this project.")

    def read(self, path: str) -> tuple[bytes, str]:
        file = self.file(path)
        if image := still_type(file):
            return file.read_bytes(), image
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if kind.startswith(("image/", "video/", "audio/")) or not text_file(file):
            raise ValueError("This file cannot be inspected as text or a still.")
        return file.read_bytes(), kind

    def thread(self, tab: str) -> Thread:
        if tab not in self.threads:

            def state() -> Json:
                view = self.tabs.get(tab)
                draft = view["draft"]
                if draft is None:
                    draft = self.drafts.fresh(view["tip"])
                    draft.pop("draft_id", None)
                    draft.pop("revision", None)
                return dict(self.snapshot, active=tab, agent_draft=draft)

            def save(edit: Json, draft_id: str | None, revision: int | None) -> None:
                thread = self.threads[tab]
                reply_id = thread.reply_id
                if not reply_id:
                    raise InvalidAction("This reply has ended.")
                self.drafts.agent_save(tab, edit, draft_id, revision, reply_id)
                thread.edited(reply_id, self.tabs.get(tab)["undo"]["summary"])

            def images() -> dict[str, str]:
                return {
                    f"u{uuid.uuid5(uuid.NAMESPACE_URL, item.id).hex}": item.path
                    for item in self.attachments.uploads()
                    if item.media_type.startswith(("image/", "video/"))
                }

            self.threads[tab] = Thread(
                self.tabs.directory(tab),
                self.root / ".trellis" / "agent",
                self.agent,
                lambda: StudioOperations(
                    tab,
                    state,
                    save,
                    self.read,
                    images,
                    media=self.media,
                    resolve_file=self.file,
                    assignment=lambda name, failed: self.tabs.assignment(tab, name, failed),
                ),
                branch=tab,
                feed=self.feed,
            )
        return self.threads[tab]

    async def close(self) -> None:
        self.closed = True
        await self.feed.close()
        await self.searches.close()
        await self.library.close()
        await self.comfyui.close()
        for thread in self.threads.values():
            await thread.close()
        self.lock.release()

    def projection(self, errors: list[str]) -> tuple[Json, list[Json], Workspaces, list[Json]]:
        reader = Reader(self.root, snapshot=True)
        project = reader.project.model_dump(mode="json")
        workspaces = Workspaces(self.root, project["settings"])
        try:
            copies = workspaces.views()
        except IndexProblem as exc:
            errors.append(str(exc))
            copies = []
        changes = evidence(reader, errors, self.evaluations)
        return project, changes, workspaces, copies

    async def update(self, state: Json) -> None:
        # Only projections queue behind another projection. No mutation, including Stop,
        # acquires this lock. Keep mutable tab access on the event loop.
        async with self.refresh_lock:
            project, changes, workspaces, copies = await asyncio.to_thread(self.projection, state["errors"])
            if state["service"]:
                try:
                    state["activity"] = await self.client.activity(self.project)
                    if any(
                        c["unfinished"] or any(r["unfinished"] for r in c["runs"] + c["observations"]) for c in changes
                    ):
                        await asyncio.to_thread(mark_interruptions, self.root, changes, state["activity"])
                except (Refused, httpx.HTTPError) as exc:
                    state["errors"].append(f"Live activity unavailable ({type(exc).__name__}).")
            if self.closed:
                raise InvalidAction("The project was closed during refresh.")
            self.drafts.workspaces = self.workspaces = workspaces
            self.drafts.defaults = project["defaults"]
            self.drafts.changes = {change["id"]: change for change in changes}
            optimus = state["optimus"] = self.searches.poll()
            self.tabs.refresh(changes, optimus["records"] if optimus else [], self.searches.dismissed)
            if self.tabs.problem:
                state["errors"].append(self.tabs.problem)
            active = self.tabs.active
            thread = (await self.thread(active).view()).model_dump(mode="json")
            state["comfyui"] = comfyui = await self.comfyui.view()
            workflows = workspaces.workflows
            if state["service"] and workflows and comfyui and comfyui["status"] == "ready":
                self.library.refresh(workflows, changes)
                state["errors"].extend(self.library.limitations.values())
                if self.library.failed:
                    state["errors"].append(
                        f"{self.library.failed} workflow(s) could not be added to ComfyUI's list. "
                        "Check that their nodes are installed. Studio will retry."
                    )
            if self.closed or active != self.tabs.active:
                raise InvalidAction("The active tab changed during refresh.")
            self.publish(state, project, changes, copies, thread)

    def publish(self, state: Json, project: Json, changes: list[Json], workspaces: list[Json], thread: Json) -> None:
        tabs = self.tabs.views()
        archived = self.tabs.archived()
        self.allowed = file_paths(changes)
        for workspace in workspaces:
            workspace["published"] = self.tabs.publications.get(workspace["id"])
            if workspace["available"]:
                self.allowed.add(workspace["path"])
            self.allowed.update(workspace["previews"])
        for tab in tabs + archived:
            review = (tab["draft"] or {}).get("review") or {}
            if review.get("artifact"):
                self.allowed.add(review["artifact"])
            self.allowed.update(c["path"] for c in review.get("companions", []))
            tab["replying"] = tab["id"] in self.threads and self.threads[tab["id"]].replying
            if tab["replying"]:
                tab["undo"] = None
            if tab["id"] == self.tabs.active:
                tab["thread"] = thread
        blockers = self._draft_blockers()
        for change in changes:
            evaluation = change.get("evaluation")
            if evaluation and not evaluation.get("blocked"):
                if any(run["unfinished"] and not run.get("interrupted") for run in change["runs"]):
                    evaluation["blocked"] = "A render is active or its status is unknown."
                else:
                    evaluation["blocked"] = blockers.get(change["id"])
        state.update(
            project=dict(project, path=self.project, activity_scope=self.feed.scope),
            workspaces=workspaces,
            changes=changes,
            tabs=tabs,
            archived=archived,
            active=self.tabs.active,
        )
        if state["optimus"]:
            state["optimus"]["dismissed"] = sorted(
                {entry["search"] for tab in tabs + archived for entry in tab["entries"] if entry.get("dismissed")}
            )
        self.snapshot = state

    def _draft_blockers(self) -> dict[str, str]:
        """An ordinary draft keeps its reviewed rubric until the operator finishes it."""
        blocked = {}
        for branch in self.tabs.views() + self.tabs.archived():
            draft = branch["draft"] or {}
            parent = draft.get("parent")
            if parent and not draft.get("retry_of") and not self.tabs.is_split(branch["id"], parent):
                blocked[parent] = f"Finish the draft on {branch['title']} before extending its inherited rubric."
        return blocked

    async def _lock_sample(self, tab: str, args: Json) -> None:
        change = args["change"]
        source = self.drafts.changes.get(change, {})
        if not source.get("eligible") or source.get("outcome") != "completed":
            raise InvalidAction("Choose a completed workflow with a retained graph.")
        prepared = await asyncio.to_thread(lock_sample, self.root, args, self.drafts.fresh(change))
        branch = self.tabs.get(tab)
        if args.get("branch") or branch["tip"] != change:
            tab = self.tabs.open(change, tab)
        else:
            # An edit or agent answer may have arrived while the sample was being read.
            draft = branch["draft"]
            occupied = (
                branch["pending"] or unresolved_search(branch) or (tab in self.threads and self.threads[tab].replying)
            )
            if draft:
                kind = draft["source"]["kind"]
                saved = {k: v for k, v in draft.items() if k not in ("draft_id", "revision")}
                pristine = kind in ("instruction", "edits") and same(saved, self.drafts.fresh(change, kind))
                occupied = occupied or not pristine
                prepared["source"] = draft["source"]
            if occupied:
                message = "This branch has work in progress. Lock on a new branch instead."
                raise Refused([{"field": "branch", "message": message}])
        self.tabs.draft(tab, self.drafts._stamp(prepared))

    async def _reviewed(self, identifier: str) -> Json:
        """An ordinary approval must still have the effective rubric last shown for its basis."""
        _, current = await asyncio.to_thread(self.evaluations.current, identifier)
        shown = self.drafts.changes.get(identifier)
        if shown is None:
            raise InvalidAction("Refresh to load the workflow before approval.")
        if not same(current["effective"], effective(shown)):
            raise InvalidAction(
                "The evaluation criteria changed. Refresh and review the inherited checks before approval."
            )
        return current

    async def send(self, request: Send) -> None:
        if self.tabs.damaged:
            raise InvalidAction(self.tabs.problem or "Restore the branch index before editing.")
        self.tabs.get(request.tab)
        attachments = request.attachments
        pictures = resolve(self.snapshot, request.pictures)
        labels = {
            f"a{i}": str(self.attachments.file(key).relative_to(self.root)) for i, key in enumerate(attachments, 1)
        }
        try:
            resources = await self.client.equipment(self.project)
        except (httpx.HTTPError, Refused):
            # A saved project remains readable while Loam is offline.
            resources = []
        await self.thread(request.tab).send(
            request.text,
            attachments,
            pictures=pictures,
            labels=labels,
            basis=request.basis,
            equipment=tuple(r for r in resources if r["effect"] == "read"),
        )

    async def act(self, action: str, args: Json) -> str | None:
        tab = args.get("tab") or self.tabs.active
        if self.tabs.damaged and action not in {"select", "open", "stop", "stop_search", "stop_reply"}:
            raise InvalidAction(self.tabs.problem or "Restore the branch index before editing.")
        branch = self.tabs.get(tab)
        match action:
            case "submit":
                draft = branch["draft"] or {}
                parent = draft.get("parent")
                if parent and not draft.get("retry_of") and not self.tabs.is_split(tab, parent):
                    await self._reviewed(parent)
                # Drafts checks the displayed revision again after the read.
                return await self.drafts.edit(action, tab, args)
            case "explore":
                start = args["mandate"].get("start")
                split = start != branch["tip"]
                if not split and (branch["draft"] or branch["pending"] or unresolved_search(branch)):
                    raise InvalidAction("Finish the current work or open a new branch first.")
                if start and not self.drafts.changes.get(start, {}).get("eligible"):
                    raise InvalidAction("Choose a starting workflow with a retained artifact.")
                if start:
                    recipient = self.drafts.changes[start]
                    if warning := (recipient.get("evaluation") or {}).get("warning"):
                        raise InvalidAction(warning)
                    if not split and not self.tabs.is_split(tab, start):
                        reviewed = await self._reviewed(start)
                        protect(reviewed["effective"], args["mandate"].get("rubric", {}))
                        if self.tabs.get(tab)["draft"]:
                            raise InvalidAction("Finish the current work or open a new branch first.")
                search_id = await self.searches.act(action, args)
                if not search_id:
                    raise InvalidAction("No exploration ID returned. Check activity before retrying.")
                if split:
                    tab = self.tabs.open(start, tab if start else None)
                self.tabs.begin_search(tab, search_id, start)
                return search_id
            case "stop_search":
                return await self.searches.act(action, args)
            case "adopt" | "dismiss":
                search = args["id"]
                if unresolved_search(branch) != search:
                    raise InvalidAction("Choose the exploration awaiting a decision on this branch.")
                view = self.searches.view or {}
                if not branch["entries"][-1].get("finished") or any(
                    item["id"] == search for item in view.get("activity") or []
                ):
                    raise InvalidAction("Wait for the exploration to finish before choosing a result.")
                if action == "dismiss":
                    self.tabs.dismiss(tab, search)
                else:
                    tried = self.drafts.changes.get(args["change"], {})
                    if tried.get("outcome") != "completed" or not tried.get("eligible"):
                        raise InvalidAction("This attempt has no usable workflow.")
                    self.tabs.adopt(tab, search, args["change"])
            case "select":
                self.tabs.select(tab)
            case "open":
                self.tabs.open(args.get("tip"), args.get("from"))
            case "rename":
                self.tabs.rename(tab, args["title"])
            case "archive":
                self.tabs.close(tab)
            case "restore":
                self.tabs.restore(tab)
            case "lock_sample":
                await self._lock_sample(tab, args)
            case "add_evaluations":
                if branch["tip"] != args["change"] or branch["pending"] or unresolved_search(branch):
                    raise InvalidAction("Choose the completed branch tip before adding evaluations.")
                if reason := self._draft_blockers().get(args["change"]):
                    raise InvalidAction(reason)
                return await self.evaluations.add(self.client, args, self.drafts.limits())
            case "discard_evaluations":
                await self.evaluations.discard(self.client, args)
            case "execute":
                change = self.drafts.changes.get(args["change"])
                if change is None:
                    raise InvalidAction("Refresh to load the change before executing it.")
                # Loam overlays these overrides on the immutable construction inputs.
                evaluation = await self._reviewed(args["change"])
                if evaluation.get("pending"):
                    raise InvalidAction("Review the retained first execution under Add evaluations.")
                initial = change["submission"].get("execution") or {}
                repeat = {**execution(args["count"]), "inputs": initial.get("inputs", {})}
                if not same(evaluation["effective"], change.get("rubric")):
                    repeat["scoring"] = evaluation["effective"]
                accepted = await self.client.execute(
                    self.project, dict(change=args["change"], execution=repeat, limits=self.drafts.limits())
                )
                return accepted["id"]
            case "stop":
                await self.client.stop(self.project, args["id"])
            case "workspace":
                basis = args["change"]
                source = self.drafts.changes.get(basis)
                if not source or not source.get("eligible"):
                    raise InvalidAction("Choose a workflow with a retained artifact.")
                identifier, limitations = await self.workspaces.copy(self.client, basis)
                if self.tabs.get(tab)["tip"] != basis:
                    tab = self.tabs.open(basis, tab)
                self.tabs.claim_branch(tab)
                self.workspaces.attach(identifier, basis, tab, limitations, effective(source))
                return identifier
            case "remove_workspace":
                workspace = args["workspace"]
                if workspace in self.tabs.publications:
                    raise InvalidAction("Published supporting files stay with the published workflow.")
                if any(
                    (t["draft"] or {}).get("workspace") == workspace for t in self.tabs.views() + self.tabs.archived()
                ):
                    raise InvalidAction("Finish or cancel the workspace review before removing this copy.")
                self.workspaces.remove(workspace)
            case "stop_reply":
                await self.thread(tab).stop(args["id"])
            case "undo_edit" if tab in self.threads and self.threads[tab].replying:
                raise InvalidAction("Wait for the Studio reply to finish or stop it before undoing its edit.")
            case _:
                return await self.drafts.edit(action, tab, args)
        return None
