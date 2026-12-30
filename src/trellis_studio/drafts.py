"""Operator drafts. Preserve the actual reviewed capture through approval."""

from contextlib import suppress
from pathlib import Path
from typing import Any

import httpx
from loam.client import Client, Refused

from trellis_studio.tabs import Tabs
from trellis_studio.workspaces import Workspaces

Json = dict[str, Any]
REQUEST = (
    "parent",
    "references",
    "context",
    "source",
    "summary",
    "inputs",
    "controls",
    "rubric",
    "execution",
    "limits",
)


def execution(count: int = 1) -> Json:
    return {"count": count, "inputs": {}, "scoring": "original"}


class Drafts:
    def __init__(self, project: Path, tabs: Tabs, workspaces: Workspaces, client: Client) -> None:
        self.project = str(project)
        self.tabs = tabs
        self.workspaces = workspaces
        self.client = client
        self.changes: dict[str, Json] = {}

    def fresh(self, tip: str | None, kind: str = "instruction") -> Json:
        base = self.changes.get(tip or "", {})
        if base.get("outcome") in ("stopped", "failed") and kind != "fix":
            base = self.changes.get(base.get("parent") or "", {})
        return dict(
            parent=base.get("id"),
            references=[],
            context="",
            summary=None,
            limits={},
            inputs=base.get("submission", {}).get("inputs", {}),
            controls=base.get("effective_controls", {}),
            rubric=base.get("rubric", {"questions": [], "summaries": []}),
            execution={**execution(), "inputs": (base.get("submission", {}).get("execution") or {}).get("inputs", {})},
            source={"kind": "edits", "edits": []} if kind == "edits" else {"kind": "instruction", "instruction": ""},
        )

    async def new(self, tab: str, kind: str, change: str | None) -> None:
        view = self.tabs.get(tab)
        tip = change or view["tip"]
        fork = tip != view["tip"]
        if not fork and (view["pending"] or view["draft"]):
            raise ValueError("Finish or cancel the current change first.")
        draft = self.fresh(tip, kind)
        if kind == "retry" and tip:
            old = self.changes[tip]
            submitted = old["submission"]
            mode = submitted["kind"]
            draft.update(
                submitted, parent=old["parent"], references=old["references"], rubric=old["rubric"], retry_of=tip
            )
            draft["source"] = {**submitted["source"], "kind": mode}
            if mode in ("import", "candidate"):
                await self.review(draft, {"submission_of": tip}, mode, preserve=True)
        if fork:
            tab = self.tabs.open(tip, tab)
        self.tabs.draft(tab, draft)

    async def release(self, draft: Json) -> None:
        handle = draft.get("review", {}).get("handle")
        if handle:
            with suppress(Refused, httpx.HTTPError):
                await self.client.discard(self.project, handle)

    async def review(self, draft: Json, source: Json, kind: str, preserve: bool = False) -> None:
        review = await self.client.prepare(self.project, source, draft["parent"])
        prior = draft.get("review", {})
        for key in ("controls", "inputs"):
            if preserve:
                continue
            # Keep explicit operator choices; refresh untouched fields from the new capture.
            if not prior or prior.get(key) == draft.get(key):
                draft[key] = review.get(key, {})
        draft.update(
            review=review,
            prepare_source=source,
            reviewed_source=source,
            source={"kind": kind, "handle": review.get("handle")},
        )

    async def prepare(self, tab: str, args: Json) -> None:
        view = self.tabs.get(tab)
        prior = view["draft"] or {}
        workspace = args.get("workspace")
        if not workspace and prior and prior.get("source", {}).get("kind") in ("import", "candidate"):
            draft = dict(prior)
            source = {"path": args["path"]} if args.get("path") else draft["prepare_source"]
            await self.review(draft, source, draft["source"]["kind"])
            self.tabs.draft(tab, draft)
            await self.release(prior)
            return
        item = next((w for w in self.workspaces.views() if w["id"] == workspace), None)
        if workspace and not item:
            raise ValueError("Workspace is unavailable.")
        tip = item["parent"] if item else None
        draft = self.fresh(tip, "fix")
        if item:
            draft.update(workspace=workspace, rubric=item["rubric"])
        else:
            draft["execution"] = None
        await self.review(draft, {"path": args["path"]}, "candidate" if item else "import")
        if tip != view["tip"] or prior or view["pending"]:
            tab = self.tabs.open(tip, tab if tip else None)
        self.tabs.draft(tab, draft)

    async def edit(self, action: str, tab: str, args: Json) -> None:
        if action == "draft":
            return await self.new(tab, args["kind"], args.get("change"))
        if action in ("prepare", "refresh"):
            return await self.prepare(tab, args)
        current = self.tabs.get(tab)["draft"]
        if not current:
            raise ValueError("This draft is no longer open.")
        if action == "cancel":
            self.tabs.draft(tab, None)
            await self.release(current)
        elif action == "save":
            draft = args["draft"]
            if draft.get("review") != current.get("review"):
                raise ValueError("The reviewed capture changed. Reopen this draft before editing.")
            self.tabs.draft(tab, draft)
            if draft.get("workspace") and any(w["id"] == draft["workspace"] for w in self.workspaces.views()):
                self.workspaces.rubric(draft["workspace"], draft["rubric"])
        elif action == "submit":
            result = await self.client.change(self.project, {key: current[key] for key in REQUEST})
            self.tabs.accepted(tab, result["id"])
        else:
            raise ValueError("Unknown action")
