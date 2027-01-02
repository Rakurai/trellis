"""Operator drafts. Preserve the actual reviewed capture through approval.

Every stored draft carries a `draft_id` and a positive `revision`. A replacement draft gets a fresh id; each save,
including the agent's, increments the revision by one. Saves, refreshes, cancels and approvals must name the
revision they were made against, so a superseded view can never overwrite or approve newer work.
"""

import copy
import json
import re
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any

import httpx
from loam.client import Client, Refused

from trellis_studio.agent.draft_tools import effective_inputs
from trellis_studio.errors import InvalidAction
from trellis_studio.tabs import Tabs
from trellis_studio.workflow_files import is_snapshot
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
SUPERSEDED = "This draft changed since you opened it. Reload it and try again."
_INTEGER = re.compile(r"[0-9]{1,20}")
_RANDOMNESS = re.compile(r"controls\.randomness\.(\d+)\.policy")
_OWNED = frozenset({"parent", "retry_of", "lock", "review", "workspace"})
"""Draft fields only a new or replacement draft may set. The agent cannot write them."""
_SINGULAR = {"questions": "question", "summaries": "summary"}


def execution(count: int = 1) -> Json:
    return {"count": count, "inputs": {}, "scoring": "original"}


def same(left: object, right: object) -> bool:
    """Equality that compares types, so 1, True and "1" differ.

    An integral float equals its integer, since the browser's JSON drops the trailing `.0`. The comparison stays
    exact, so a large seed never matches its rounded float."""
    if type(left) in (int, float) and type(right) in (int, float):
        return bool(left == right)
    if type(left) is not type(right):
        return False
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right, strict=True))
    return left == right


def effective(change: Json) -> Json:
    """The rubric a draft built on `change` inherits: its operator-approved extensions, else the literal rubric."""
    found = (change.get("evaluation") or {}).get("effective")
    return found if found is not None else (change.get("rubric") or {"questions": [], "summaries": []})


class InheritedCheck(InvalidAction):
    """Only a new branch can change this inherited question or summary."""


def protect(inherited: Json, proposed: Json) -> None:
    """Refuse a rubric that removes or redefines an inherited question or summary. Additions are allowed."""
    for kind, noun in _SINGULAR.items():
        rows = proposed.get(kind, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise InvalidAction(f"The rubric {kind} must be a list of {noun} definitions.")
        indexed = {row.get("id"): row for row in rows}
        if len(indexed) != len(rows):
            raise InvalidAction(f"Two {kind} share an id. Give each {noun} its own id.")
        for old in inherited.get(kind) or []:
            now = indexed.get(old["id"])
            if now is None:
                raise InheritedCheck(
                    f"Inherited {noun} {old.get('id')} cannot be removed here. Use New branch from here to remove it."
                )
            if not same(old, now):
                raise InheritedCheck(
                    f"Inherited {noun} {old.get('id')} cannot be changed here. Use New branch from here to redefine it."
                )


def _normalize_draw_count(draft: Json) -> Json:
    """Match ComfyUI execution for reviewed or locked graphs. A new instruction may introduce seeds."""
    run = draft.get("execution")
    controls = draft.get("controls") or {}
    rows = controls.get("randomness")
    frozen = controls.get("frozen")
    if not isinstance(frozen, list):
        frozen = []
    known = draft["source"]["kind"] in ("candidate", "edits") or draft.get("lock")
    if run and isinstance(rows, list) and (rows or known) and all(
        row.get("policy") == "fixed" or row.get("path") in frozen for row in rows
    ):
        return {**draft, "execution": {**run, "count": 1}}
    return draft


def wire_controls(controls: Json) -> Json:
    """Controls for the service: decimal-string seed starts become integers the browser cannot hold exactly."""
    rows = controls.get("randomness")
    if not isinstance(rows, list):
        return controls
    converted = [
        {**row, "start": int(row["start"])}
        if isinstance(row, dict) and isinstance(row.get("start"), str) and _INTEGER.fullmatch(row["start"])
        else row
        for row in rows
    ]
    return {**controls, "randomness": converted}


def objections(draft: Json) -> list[dict[str, str]]:
    """Reviewed fields that still await an operator decision, as dotted field objections.

    An input binding is resolved by a non-empty path. A randomness policy is resolved when the operator chose a policy
    that differs from the suggestion, confirmed it against this capture, or is retrying an accepted submission."""
    review = draft.get("review") or {}
    suggestions = (review.get("controls") or {}).get("randomness") or []
    rows = (draft.get("controls") or {}).get("randomness") or []
    found: list[dict[str, str]] = []
    for issue in review.get("unresolved") or []:
        field = str(issue.get("field", ""))
        if field.startswith("inputs."):
            value = (draft.get("inputs") or {}).get(field.removeprefix("inputs."))
            if isinstance(value, dict) and str(value.get("path") or "").strip():
                continue
        elif match := _RANDOMNESS.fullmatch(field):
            index = int(match.group(1))
            suggestion = suggestions[index] if index < len(suggestions) else {}
            path = suggestion.get("path")
            row: Json = next((r for r in rows if r.get("path") == path), {})
            confirmed = (draft.get("confirmed") or {}).get(path) == review.get("handle")
            if row.get("policy") and (row["policy"] != suggestion.get("policy") or confirmed or draft.get("retry_of")):
                continue
        found.append({"field": field, "message": str(issue.get("message") or "Resolve this before approving.")})
    return found


def _changed(old: object, new: object, path: str, depth: int = 0) -> list[tuple[str, object]]:
    """Paths whose value differs, to two levels, with the new value."""
    if isinstance(old, dict) and isinstance(new, dict) and depth < 2:
        return [
            found
            for key in sorted(old.keys() | new.keys())
            for found in _changed(old.get(key), new.get(key), f"{path}.{key}" if path else key, depth + 1)
        ]
    return [] if same(old, new) else [(path, new)]


def _file(binding: object) -> str | None:
    if isinstance(binding, dict) and str(binding.get("path") or "").strip():
        return Path(str(binding["path"])).name
    return None


def _change_label(before: Json, path: str, value: object) -> str:
    """A changed input names its old and new file and any render override that still governs renders.
    Other short values show as `path to value`."""
    name = path.removeprefix("inputs.")
    if name != path and (new := _file(value)):
        was = effective_inputs(before).get(name) or {}
        old = Path(was["build"]).name if isinstance(was.get("build"), str) else None
        label = f"{path} from {old} to {new}" if old else f"{path} to {new}"
        if isinstance(was.get("render_override"), str):
            label += f" (render override {Path(was['render_override']).name} still governs renders)"
        return label
    if isinstance(value, str | int | float | bool) and len(json.dumps(value)) <= 40:
        return f"{path} to {json.dumps(value)}"
    return path


def describe(before: Json, after: Json) -> str:
    """What the agent changed between two drafts, as `path to value` for short values, else just the path."""
    skipped = {"draft_id", "revision"}
    paths = _changed(
        {k: v for k, v in before.items() if k not in skipped}, {k: v for k, v in after.items() if k not in skipped}, ""
    )
    parts = [_change_label(before, path, value) for path, value in paths]
    if not parts:
        return "Made no visible change to the draft"
    shown = "; ".join(parts[:4])
    return f"Changed {shown}" + (f" and {len(parts) - 4} more" if len(parts) > 4 else "")


def _check(current: Json, draft_id: object, revision: object) -> None:
    if draft_id != current.get("draft_id") or type(revision) is not int or revision != current.get("revision"):
        raise InvalidAction(SUPERSEDED)


def unresolved_search(branch: Json) -> str | None:
    entries = branch.get("entries", [])
    if entries:
        last = entries[-1]
        if not last.get("adopted") and not last.get("dismissed"):
            return str(last["search"]) if "search" in last else None
    return None


def _repair_context(change: Json) -> str:
    """Keep the intended edit and its reported cause together for repair."""
    source = change["submission"].get("source", {})
    intent = source.get("instruction") or source.get("edits") or change.get("summary")
    details = [f"Repair {change['id']}"]
    if intent:
        details.append(intent if isinstance(intent, str) else json.dumps(intent, ensure_ascii=False))
    for item in change.get("diagnostics", []):
        if "run" in item:
            item = next((run for run in change.get("runs", []) if run["id"] == item["run"]), item)
            details.extend(json.dumps(error, ensure_ascii=False) for error in item.get("diagnostics", []))
        else:
            details.append(json.dumps(item, ensure_ascii=False))
    for correction in change.get("corrections", []):
        causes = [correction["cause"], *correction.get("additional_causes", [])]
        stage = correction.get("stage") or "unknown"
        details.append(
            f"Before correction {correction['number']} · stage {stage} · {json.dumps(causes, ensure_ascii=False)}"
        )
    return "\n".join(details)


def _blank(summary: object) -> bool:
    return summary is None or (isinstance(summary, str) and not summary.strip())


class Drafts:
    def __init__(self, project: Path, tabs: Tabs, workspaces: Workspaces, client: Client) -> None:
        self.project = str(project)
        self.tabs = tabs
        self.workspaces = workspaces
        self.client = client
        self.changes: dict[str, Json] = {}
        self.defaults: Json = {}
        """Project sample defaults for new drafts (`count`). Studio sets them."""
        self.approving: set[str] = set()
        """Tabs whose approval awaits the service. The agent cannot write these."""

    def limits(self) -> Json:
        seconds = self.defaults.get("trellis_request_seconds")
        return {"seconds": seconds} if seconds is not None else {}

    def fresh(self, tip: str | None, kind: str = "instruction") -> Json:
        base = self.changes.get(tip or "", {})
        if (base.get("interrupted") or base.get("outcome") in ("stopped", "failed")) and kind != "fix":
            base = self.changes.get(base.get("parent") or "", {})
        controls = base.get("effective_controls", {})
        count = int(self.defaults.get("count") or self.defaults.get("samples") or 1)
        draft = dict(
            parent=base.get("id"),
            references=[],
            context="",
            summary=None,
            limits=self.limits(),
            inputs=base.get("submission", {}).get("inputs", {}),
            controls=controls,
            rubric=copy.deepcopy(effective(base)),
            execution={
                **execution(count),
                "inputs": (base.get("submission", {}).get("execution") or {}).get("inputs", {}),
            },
            source={"kind": "edits", "edits": []} if kind == "edits" else {"kind": "instruction", "instruction": ""},
        )
        return _normalize_draw_count(draft)

    @staticmethod
    def _stamp(draft: Json, draft_id: str | None = None, revision: int = 1) -> Json:
        return {**_normalize_draw_count(draft), "draft_id": draft_id or str(uuid.uuid4()), "revision": revision}

    def _guard(self, tab: str, draft: Json, prior: Json | None = None) -> None:
        """Refuse a draft whose rubric drops or redefines what its basis passes on.

        An explicit split (a branch opened at its basis with nothing submitted) may edit freely. A Retry protects only
        the inherited items its literal submitted rubric kept."""
        parent = self.changes.get(draft.get("parent") or "")
        if parent is None or self.tabs.is_split(tab, draft.get("parent")):
            return
        inherited = copy.deepcopy(effective(parent))
        if draft.get("retry_of"):
            literal = (self.changes.get(draft["retry_of"]) or {}).get("rubric") or {}
            for kind in _SINGULAR:
                kept = literal.get(kind) or []
                inherited[kind] = [r for r in inherited.get(kind) or [] if any(same(r, k) for k in kept)]
        if prior:
            # A first render may finish while this draft is open. Keep edits saveable
            # until the operator includes the new items or branches. Approval checks all.
            for kind in _SINGULAR:
                rows = (prior.get("rubric") or {}).get(kind, [])
                inherited[kind] = [q for q in inherited.get(kind, []) if any(same(q, row) for row in rows)]
        protect(inherited, draft.get("rubric") or {})

    def _retrying(self, tab: str, draft: Json) -> bool:
        """Whether `retry_of` names the failed tip of this branch, the only thing that makes a draft a Retry."""
        change = self.changes.get(draft.get("retry_of") or "")
        return bool(
            change
            and change.get("outcome") == "failed"
            and self.tabs.get(tab)["tip"] == draft["retry_of"]
            and draft.get("parent") == change.get("parent")
        )

    def _fork(self, tab: str, current: Json, args: Json) -> None:
        """Open a new editable branch at this draft's basis holding a copy of it, selected, with a new identity.

        A prepared capture moves to the new branch in one write, so its handle is never held twice and the original
        branch keeps its tip, changes and conversation but not that draft. An ordinary draft is copied."""
        _check(current, args.get("draft_id"), args.get("revision"))
        if tab in self.approving:
            raise InvalidAction("The operator is approving this draft.")
        draft = {k: v for k, v in copy.deepcopy(current).items() if k != "retry_of"}
        self.tabs.fork(tab, self._stamp(draft), move=bool((current.get("review") or {}).get("handle")))

    async def new(
        self, tab: str, kind: str, change: str | None, instruction: str | None = None, inputs: Json | None = None
    ) -> None:
        view = self.tabs.get(tab)
        tip = change or view["tip"]
        fork = tip != view["tip"]
        if tip and tip not in self.changes:
            raise InvalidAction("Refresh to load the selected workflow before editing.")
        if kind == "retry" and (fork or not tip or self.changes[tip].get("outcome") != "failed"):
            raise InvalidAction("Retry is only available for the failed tip of this branch.")
        if kind == "fix" and (not tip or not self.changes[tip].get("eligible")):
            raise InvalidAction("Fix this needs a retained workflow.")
        if not fork and (view["pending"] or view["draft"] or unresolved_search(view)):
            raise InvalidAction("Finish or cancel the current change first.")
        draft = self.fresh(tip, kind)
        if inputs:
            if kind != "instruction" or tip is not None:
                raise InvalidAction("Attach initial files only when starting a workflow.")
            draft["inputs"] = inputs
        if instruction is not None:
            if kind != "instruction":
                raise InvalidAction("Only an instruction draft can start with a description.")
            draft["source"]["instruction"] = instruction
        if kind == "fix" and tip:
            draft["context"] = _repair_context(self.changes[tip])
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
        self.tabs.draft(tab, self._stamp(draft))

    async def release(self, draft: Json) -> None:
        handle = draft.get("review", {}).get("handle")
        if handle:
            with suppress(Refused, httpx.HTTPError):
                await self.client.discard(self.project, handle)

    async def review(self, draft: Json, source: Json, kind: str, preserve: bool = False) -> None:
        prior = draft.get("review", {})
        imported = kind == "import" and is_snapshot(source.get("path", "")) and not preserve
        try:
            review = await self.client.prepare(self.project, source, draft["parent"])
        except (Refused, httpx.HTTPError) as exc:
            if prior or not imported:
                raise
            # A new project's renderer may still be starting. Keep the retained file and allow Refresh.
            message = "Workflow saved. Refresh review once the project services are ready."
            if isinstance(exc, Refused):
                message += " " + " ".join(issue["message"] for issue in exc.errors)
            review = {"handle": None, "unresolved": [{"field": "source.path", "message": message}]}
        if imported and review.get("inputs"):
            # A filename match in a different project is never consent to use that project's media.
            required = [
                {"field": f"inputs.{name}", "message": f"Assign a project file to input {name!r}."}
                for name in review["inputs"]
            ]
            review = {**review, "inputs": {}, "unresolved": [*review.get("unresolved", []), *required]}
        if draft.get("workspace") and not review.get("handle"):
            issues = review.get("unresolved", [])
            reason = " ".join(issue["message"] for issue in issues) or "No usable capture."
            recovery = "The previous review is retained." if prior else "Review the saved workflow or another preview."
            raise InvalidAction(f"{reason} {recovery}")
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

    async def refresh(self, tab: str, args: Json) -> None:
        """Re-capture the open reviewed draft, keeping its identity and advancing its revision."""
        prior = self.tabs.get(tab)["draft"]
        if not prior or not prior.get("review") or prior.get("source", {}).get("kind") not in ("import", "candidate"):
            raise InvalidAction("This draft has no reviewed capture to refresh.")
        _check(prior, args.get("draft_id"), args.get("revision"))
        if tab in self.approving:
            raise InvalidAction("The operator is approving this draft.")
        draft = dict(prior)
        source = {"path": args["path"]} if args.get("path") else draft["prepare_source"]
        if workspace := draft.get("workspace"):
            self._belongs(self._workspace(workspace), source.get("path"))
        await self.review(draft, source, draft["source"]["kind"])
        # The service call awaited: a save, replacement, approval or retirement may have landed meanwhile.
        current = self.tabs.get(tab)["draft"]
        try:
            if (
                not current
                or current.get("draft_id") != prior["draft_id"]
                or current.get("revision") != prior["revision"]
                or tab in self.approving
            ):
                raise InvalidAction(SUPERSEDED)
            if workspace:
                self._workspace(workspace)
        except InvalidAction:
            await self.release(draft)
            raise
        self.tabs.draft(tab, self._stamp(draft, prior["draft_id"], prior["revision"] + 1))
        await self.release(prior)

    def _workspace(self, identifier: str) -> Json:
        """The workspace if it is still open to publication."""
        item = next((w for w in self.workspaces.views() if w["id"] == identifier), None)
        if item is None:
            raise InvalidAction("Workspace is unavailable.")
        if identifier in self.tabs.publications:
            raise InvalidAction(
                "This workspace was already published. Continue editing the published workflow instead."
            )
        return item

    @staticmethod
    def _belongs(item: Json, path: object) -> None:
        workflow = item.get("path") if item.get("available") else None
        if not path or (path != workflow and path not in item.get("previews", [])):
            raise InvalidAction("Choose this workspace's saved workflow or one of its previews.")

    async def prepare(self, tab: str, args: Json) -> None:
        if args.get("draft_id") is not None or args.get("revision") is not None:
            return await self.refresh(tab, args)
        workspace = args.get("workspace")
        item = self._workspace(workspace) if workspace else None
        if item:
            self._belongs(item, args["path"])
            for view in self.tabs.views() + self.tabs.archived():
                if (view["draft"] or {}).get("workspace") == workspace:
                    raise InvalidAction(
                        f"This workspace is under review on {view['title']}. Refresh or cancel that review first."
                    )
        tip = item["parent"] if item else None
        draft = self.fresh(tip, "fix")
        if item:
            draft.update(parent=tip, workspace=item["id"], rubric=copy.deepcopy(item["rubric"]))
            draft["execution"] = execution(draft["execution"]["count"])
        else:
            draft["execution"] = None
        await self.review(draft, {"path": args["path"]}, "candidate" if item else "import")
        try:
            target = self._place(tab, tip, draft, item)
        except InvalidAction:
            await self.release(draft)
            raise
        self.tabs.draft(target, self._stamp(draft))

    def _place(self, tab: str, tip: str | None, draft: Json, item: Json | None) -> str:
        """Choose and select the branch for a captured draft from the state after the service call.

        A workspace uses its own branch while that is still on its basis with nothing in its next position. Otherwise
        a new branch opens at the basis, sharing the workspace branch's conversation: the copy is never rebased and a
        concurrent draft is never replaced."""
        candidate = (item or {}).get("tab") or tab
        view = self.tabs.get(candidate)
        if view["tip"] == tip and not (view["draft"] or view["pending"] or unresolved_search(view)):
            if item and not self.tabs.is_split(candidate, tip):
                # A workspace may predate later evaluations of its parent.
                inherited = copy.deepcopy(effective(self.changes.get(tip or "", {})))
                for kind in _SINGULAR:
                    rows = draft["rubric"].setdefault(kind, [])
                    known = {row["id"] for row in rows}
                    rows.extend(q for q in inherited.get(kind, []) if q["id"] not in known)
                protect(inherited, draft["rubric"])
            self.tabs.restore(candidate)
            return candidate
        return self.tabs.open(tip, candidate if tip else None)

    async def edit(self, action: str, tab: str, args: Json) -> str | None:
        """Apply a draft action. Returns the accepted change id for a submission, else None."""
        if action == "draft":
            await self.new(tab, args["kind"], args.get("change"), args.get("instruction"), args.get("inputs"))
            return None
        if action in ("prepare", "refresh"):
            await self.prepare(tab, args)
            return None
        current = self.tabs.get(tab)["draft"]
        if not current:
            raise InvalidAction("This draft is no longer open.")
        if action == "fork_draft":
            self._fork(tab, current, args)
        elif action == "cancel":
            _check(current, args.get("draft_id"), args.get("revision"))
            self.tabs.draft(tab, None)
            await self.release(current)
        elif action == "save":
            draft = args["draft"]
            _check(current, draft.get("draft_id"), draft.get("revision"))
            if (
                draft.get("parent") != current.get("parent")
                or draft.get("retry_of") != current.get("retry_of")
                or draft.get("workspace") != current.get("workspace")
            ):
                raise InvalidAction("The draft basis changed. Open a new draft to use another workflow.")
            captured: tuple[str, ...] = (
                ("review", "source", "reviewed_source") if current.get("review") else ("review",)
            )
            if current.get("workspace"):
                captured += ("prepare_source",)
            if any(not same(draft.get(key), current.get(key)) for key in captured):
                raise InvalidAction("The reviewed capture changed. Reopen this draft before editing.")
            if not same(draft.get("lock"), current.get("lock")):
                raise InvalidAction("The sample lock cannot be changed here. Start a replacement draft to unlock.")
            self._guard(tab, draft, current)
            self.tabs.draft(tab, self._stamp(draft, current["draft_id"], current["revision"] + 1))
            if draft.get("workspace") and any(w["id"] == draft["workspace"] for w in self.workspaces.views()):
                self.workspaces.rubric(draft["workspace"], draft["rubric"])
        elif action == "input_notice":
            _check(current, args.get("draft_id"), args.get("revision"))
            self.tabs.assignment(tab, args["name"], args["failed"], override=args["override"])
        elif action == "undo_edit":
            self._undo_edit(tab, current, args)
        elif action == "submit":
            return await self.submit(tab, current, args["draft"])
        else:
            raise InvalidAction("Unknown action")
        return None

    async def submit(self, tab: str, current: Json, shown: Json) -> str:
        """Approve exactly the stored draft the operator saw: same identity, revision and saved content."""
        if not same(shown, current):
            raise InvalidAction(SUPERSEDED)
        if current.get("retry_of") and not self._retrying(tab, current):
            raise InvalidAction("This Retry no longer matches the failed workflow. Open a new draft.")
        if workspace := current.get("workspace"):
            if workspace in self.tabs.publications:
                raise InvalidAction("This workspace was already published. Continue editing the published workflow.")
            view = self.tabs.get(tab)
            if view["pending"] or view["tip"] != current.get("parent") or unresolved_search(view):
                raise InvalidAction(
                    "This branch moved on since the review. Use New branch from here to publish on a separate branch."
                )
        self._guard(tab, current)
        if current["source"]["kind"] == "edits" and not current["source"].get("edits"):
            raise Refused([{"field": "source.edits", "message": "Make an exact edit."}])
        if found := objections(current):
            raise Refused(found)
        warning = ((self.changes.get(current.get("parent") or "") or {}).get("evaluation") or {}).get("warning")
        if warning and not current.get("retry_of"):
            raise Refused([{"field": "rubric", "message": str(warning)}])
        scoring = (current.get("execution") or {}).get("scoring")
        if current["source"].get("kind") == "candidate" and scoring != "original":
            message = "A publication runs fresh, scored by its original rubric."
            raise Refused([{"field": "execution", "message": message}])
        approved = _normalize_draw_count(current)
        request = {key: approved[key] for key in REQUEST}
        if isinstance(request["controls"], dict):
            request["controls"] = wire_controls(request["controls"])
        self.approving.add(tab)
        try:
            result = await self.client.change(self.project, request)
            self.tabs.accepted(tab, result["id"])
        finally:
            self.approving.discard(tab)
        return str(result["id"])

    def agent_save(self, tab: str, edit: Json, draft_id: str | None, revision: int | None, reply_id: str = "") -> None:
        """Merge the agent's fields into the draft it was shown (`draft_id`/`revision` None: no stored draft).

        The first save of a reply keeps the draft as it stood for one-step Undo; later saves of that reply extend
        the same Undo. Without a `reply_id` every save keeps its own."""
        if tab in self.approving:
            raise InvalidAction("The operator is approving this draft. Do not change it.")
        if found := sorted(_OWNED & edit.keys()):
            raise InvalidAction(f"The draft's {', '.join(found)} cannot be changed here. Start a new draft instead.")
        view = self.tabs.get(tab)
        if unresolved_search(view):
            raise InvalidAction("The exploration occupies this branch. You can inspect it or start another branch.")
        if view["pending"]:
            raise InvalidAction("A submitted change is pending.")
        current = view["draft"]
        owns_title = self.tabs.agent_summary(tab)
        shown = (current or {}).get("summary")
        if "summary" in edit and not (_blank(shown) or owns_title):
            # The operator's title, or one of unknown origin, outlasts any agent title.
            edit = {k: v for k, v in edit.items() if k != "summary"}
        elif "summary" in edit:
            owns_title = not _blank(edit["summary"])
        if current is None:
            if draft_id is not None or revision is not None:
                raise InvalidAction(SUPERSEDED)
            base = self.fresh(view["tip"])
            saved = self._stamp({**base, **edit})
        else:
            _check(current, draft_id, revision)
            base = current
            saved = self._stamp({**current, **edit}, current["draft_id"], current["revision"] + 1)
        if current and current.get("review") and not same(saved.get("source"), current.get("source")):
            raise InvalidAction("Only an explicit refresh can replace a reviewed capture.")
        self._guard(tab, saved, current)
        held = self.tabs.held_undo(tab)
        if reply_id and held and held["reply_id"] == reply_id:
            before = held["before"]
            before_given = held.get("before_agent_summary", False)
            base = before if before is not None else self.fresh(view["tip"])
        else:
            before = current
            before_given = self.tabs.agent_summary(tab)
        undo = {
            "reply_id": reply_id,
            "summary": describe(base, saved),
            "before": before,
            "before_agent_summary": before_given,
        }
        self.tabs.draft(tab, saved, undo, owns_title)

    def _undo_edit(self, tab: str, current: Json, args: Json) -> None:
        """Restore the draft as it stood before the agent's latest reply, as a new revision of the same draft."""
        held = self.tabs.held_undo(tab)
        if held is None:
            raise InvalidAction("There is no agent edit to undo. The draft changed since it.")
        _check(current, args.get("draft_id"), args.get("revision"))
        if tab in self.approving:
            raise InvalidAction("The operator is approving this draft.")
        before = held["before"]
        revision = current["revision"] + 1
        self.tabs.draft(
            tab,
            None if before is None else self._stamp(before, before["draft_id"], revision),
            agent_summary=held.get("before_agent_summary", False),
        )
