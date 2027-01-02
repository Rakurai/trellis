"""The operator's branches (tabs): their changes, drafts, exploration groups and each conversation thread.

Loam owns the workflow graph. This index only records which branch each change belongs to, so it is durable project
data: placements, names, archives, retry replacements and exploration groups are written when they happen and read
back unchanged. A tab's conversation is the thread of the same id, in `threads/<tab>` under the state directory. A tab
opened from another tab shares that tab's first records through a `ParentLink`, so archiving never touches thread files.

An entry is `{"change", "prior"}` (prior holds attempts a Retry replaced) or an exploration group with the keys of
`ExplorationGroup`. A group's follow-up is also the next change entry, so it appears once in the timeline.
Work the operator did not place is `external`: it is discovered from the graph and never extends an operator branch.
"""

import copy
import json
import logging
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, StrictInt

from trellis_studio.api import BranchChange, ExplorationGroup
from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically
from trellis_studio.errors import ErrorKind, InvalidAction, StudioError
from trellis_studio.thread import (
    ParentLink,
    PrefixUnreadable,
    conversation_count,
    new_record,
    record_in,
)

logger = logging.getLogger("trellis_studio")

_FILE = "tabs.json"
_TITLE = 60
_LOST = (
    "Studio found no saved branch organization for this project, so branches were listed from the workflow lineage. "
    "Names, archived branches, drafts and exploration groupings are not recovered."
)


class IndexProblem(ValueError):
    """A stored index (tabs or workspaces) exists but cannot be read as valid. It is never replaced or rewritten.

    The message names the file and says how to recover; it carries no parser text."""

    def __init__(self, path: Path, what: str) -> None:
        super().__init__(
            f"The {what} file {path} cannot be read or is not valid, so Studio will not change it. "
            "Correct it, or move it aside to start with none; its contents are untouched."
        )
        self.path = path


class _Undo(BaseModel):
    reply_id: str
    summary: str
    before: dict[str, Any] | None
    before_agent_summary: bool = False


class _Record(BaseModel):
    """What a stored tab record must hold. Unknown keys are allowed and kept: the raw dicts are what is saved."""

    model_config = ConfigDict(extra="allow", strict=True)

    id: str
    title: str
    tip: str | None
    pending: str | None
    draft: dict[str, Any] | None
    undo: _Undo | None = None
    failed_inputs: list[str] = []
    failed_overrides: list[str] = []
    agent_summary: bool = False
    parent_tab: str | None
    parent: str | None
    attempt: dict[str, Any] | None
    offsets: dict[str, StrictInt]
    outcome: str | None = None
    entries: list[BranchChange | ExplorationGroup] = []
    basis: str | None = None
    external: bool = False
    named: bool = False
    interrupted: bool = False


class _Index(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    active: str
    tabs: list[_Record]
    closed: list[_Record]
    parents: dict[str, str | None] = {}
    publications: dict[str, str] = {}


def _blank(tab: str, tip: str | None, parent_tab: str | None) -> dict[str, Any]:
    return {
        "id": tab,
        "title": "Main" if tip is None else tip,
        "tip": tip,
        "pending": None,
        "draft": None,
        "undo": None,
        "parent_tab": parent_tab,
        "parent": tip,
        "attempt": None,
        "outcome": None,
        "offsets": {},
        "entries": [],
        "basis": tip,
        "external": False,
        "named": False,
        "interrupted": False,
    }


def _title(change: dict[str, Any]) -> str:
    source = (change.get("submission") or {}).get("source") or {}
    text = (change.get("submission") or {}).get("summary") or change.get("summary") or source.get("instruction")
    if isinstance(text, str) and text.strip():
        line = text.strip().splitlines()[0]
        return line if len(line) <= _TITLE else line[: _TITLE - 1] + "\u2026"
    return str(change["id"])


def _group(search: str, start: str | None) -> dict[str, Any]:
    return {
        "finished": False,
        "search": search,
        "start": start,
        "tries": [],
        "adopted": None,
        "dismissed": False,
        "follow_up": None,
    }


def _entry(change: str, prior: list[str] | None = None) -> dict[str, Any]:
    return {"change": change, "prior": prior or []}


class Tabs:
    """Persistent branch state in `<state>/tabs.json`, with thread directories in `<state>/threads/<tab>`.

    Archived tabs are kept whole (draft, conversation, entries), still readable through `get`, and come back by id
    with `restore`. An unreadable index sets `damaged`: it is never written, and tabs live in memory only."""

    def __init__(self, state: Path) -> None:
        self._state = state
        self._root = state / "threads"
        self._open: list[dict[str, Any]] = []
        self._closed: list[dict[str, Any]] = []
        self._active = ""
        self._parents: dict[str, str | None] = {}
        self.publications: dict[str, str] = {}
        self.damaged = False
        self._unreadable: str | None = None
        self._fresh = False
        self._lost = False
        self._load()
        if not self._open:
            self._active = self._create(None, None)
        elif self._active not in {t["id"] for t in self._open}:
            self._active = self._open[0]["id"]

    @property
    def active(self) -> str:
        return self._active

    @property
    def problem(self) -> str | None:
        """Why this organization cannot be trusted: an unreadable index, or none found for a project with changes."""
        return self._unreadable or (_LOST if self._lost else None)

    def directory(self, tab: str) -> Path:
        """The tab's thread directory, `<state>/threads/<tab>`."""
        return self._root / str(self._find(tab)["id"])

    def views(self) -> list[dict[str, Any]]:
        return [self._view(t) for t in self._open]

    def archived(self) -> list[dict[str, Any]]:
        return [self._view(t) for t in self._closed]

    def get(self, tab: str) -> dict[str, Any]:
        """An open or archived tab: an archived one still has replies to finish."""
        return self._view(self._find(tab))

    def select(self, tab: str) -> None:
        self._active = self._find_open(tab)["id"]
        self._save()

    def _name(self, title: str, record: dict[str, Any]) -> str:
        taken = {t["title"].casefold() for t in self._open + self._closed if t is not record}
        option = title
        number = 1
        while option.casefold() in taken:
            number += 1
            option = f"{title} {number}"
        return option

    def rename(self, tab: str, title: str) -> None:
        record = self._find(tab)
        if not title.strip():
            raise InvalidAction("A branch name cannot be empty.")
        if self._name(title.strip(), record) != title.strip():
            raise InvalidAction("Another branch has this name. Choose a different one.")
        record.update(title=title.strip(), named=True, external=False)
        self._save()

    def open(self, tip: str | None, parent_tab: str | None = None) -> str:
        """Open a tab on change `tip` and select it; return its id.

        Without `parent_tab`, the tab that owns `tip` is selected (restored if archived); with no owner an open tab
        already on `tip` is, else a new one is made. With `parent_tab` a new tab is always made, even at the parent's
        own tip: its conversation starts as the parent's up to where the parent adopted `tip` (all of it when `tip` is
        None or is the parent's current tip). When the parent never adopted `tip` itself, the nearest known ancestor
        of `tip` that it did adopt sets the split. Without either, a blank scratch tab is made."""
        if parent_tab is None and tip is not None:
            owner = self._owner(tip) or next((t for t in self._open if t["tip"] == tip), None)
            if owner is not None:
                self._unarchive(owner)
                self._active = owner["id"]
                self._save()
                return str(owner["id"])
        self._active = self._create(tip, parent_tab)
        return self._active

    def close(self, tab: str) -> None:
        """Archive the tab: out of view, with its record, draft, entries and thread files kept. Work continues."""
        record = self._find_open(tab)
        record["external"] = False
        index = self._open.index(record)
        self._open.remove(record)
        self._closed.append(record)
        if not self._open:
            self._active = self._create(None, None)
            return
        if self._active == record["id"]:
            self._active = self._open[min(index, len(self._open) - 1)]["id"]
        self._save()

    def restore(self, tab: str) -> None:
        """Bring an archived tab back exactly as it was, even one with only a draft, and select it."""
        record = self._find(tab)
        self._unarchive(record)
        self._active = record["id"]
        self._save()

    def agent_summary(self, tab: str) -> bool:
        """Whether Studio owns this draft's current history title. Unattributed titles belong to the operator."""
        return self._find(tab).get("agent_summary") is True

    def assignment(self, tab: str, name: str, failed: bool, *, override: bool = False) -> None:
        """Remember a refused assignment outside editable content and Undo."""
        record = self._find(tab)
        key = "failed_overrides" if override else "failed_inputs"
        names = set(record.get(key, []))
        if failed == (name in names):
            return
        if failed:
            names.add(name)
        else:
            names.remove(name)
        record[key] = sorted(names)
        self._save()

    def draft(
        self,
        tab: str,
        value: dict[str, Any] | None,
        undo: dict[str, Any] | None = None,
        agent_summary: bool | None = None,
    ) -> None:
        """Store the draft and any new Undo snapshot together. Other writes retire Undo.

        Keep title ownership on unrelated saves to the same draft. An operator title change
        relinquishes agent ownership even if the operator later reuses a previous title.
        """
        record = self._find(tab)
        previous = record["draft"] or {}
        if value is None:
            record.pop("agent_summary", None)
        else:
            if agent_summary is not None:
                record["agent_summary"] = agent_summary
            elif value.get("draft_id") != previous.get("draft_id") or value.get("summary") != previous.get("summary"):
                record.pop("agent_summary", None)
            record["external"] = False
        for key in ("failed_inputs", "failed_overrides"):
            if not value or value.get("draft_id") != previous.get("draft_id"):
                record.pop(key, None)
            elif record.get(key):
                before = previous if key == "failed_inputs" else previous.get("execution") or {}
                after = value if key == "failed_inputs" else value.get("execution") or {}
                record[key] = [
                    name
                    for name in record[key]
                    if before.get("inputs", {}).get(name) == after.get("inputs", {}).get(name)
                ]
        record["draft"] = value
        record["undo"] = undo
        self._save()

    def claim_branch(self, tab: str) -> None:
        """Make the branch the operator's, so external discovery never extends it or takes its changes."""
        self._find(tab)["external"] = False
        self._save()

    def is_split(self, tab: str, basis: str | None) -> bool:
        """Whether `tab` is an explicit branch still waiting for its first change at `basis`, so its rubric is free."""
        record = self._find(tab)
        return not record["entries"] and not record["external"] and basis is not None and record["basis"] == basis

    def fork(self, tab: str, draft: dict[str, Any], move: bool) -> str:
        """Open and select a new branch at the draft's basis holding `draft`; `move` takes it out of `tab`.

        One tab file write after the branch exists makes the move whole: the draft is never in both tabs."""
        source = self._find(tab)
        new = self._find(self._create(draft["parent"], tab))
        new["draft"], new["external"] = draft, False
        if "agent_summary" in source:
            new["agent_summary"] = source["agent_summary"]
        for key in ("failed_inputs", "failed_overrides"):
            if source.get(key):
                new[key] = list(source[key])
            if move:
                source.pop(key, None)
        if move:
            source["draft"] = source["undo"] = None
            source.pop("agent_summary", None)
        self._save()
        return str(new["id"])

    def held_undo(self, tab: str) -> dict[str, Any] | None:
        """The stored Undo with its `before` snapshot, for the code that extends or applies it."""
        held: dict[str, Any] | None = copy.deepcopy(self._find(tab)["undo"])
        return held

    def begin_search(self, tab: str, search: str, start: str | None) -> None:
        """Reserve the exploration's place at the end of this branch as soon as it is accepted."""
        record = self._find(tab)
        found = self._group(search)
        if found is None:
            record["entries"].append(_group(search, start))
        elif found[0] is not record and found[0]["external"]:
            self._drop(found[0], found[1])
            record["entries"].append(found[1])
        record["external"] = False
        self._ensure_active()
        self._save()

    def adopt(self, tab: str, search: str, change: str) -> None:
        """Continue from `change`, one try of the exploration. It becomes the tip and the next draft's basis."""
        record, group = self._decidable(tab, search)
        if change not in {t["change"] for t in group["tries"]}:
            raise InvalidAction("That change is not a try of this exploration.")
        if group["dismissed"] or group["adopted"] not in (None, change):
            raise InvalidAction("This exploration has already been settled.")
        group["adopted"] = change
        count = self._count(record["id"])
        if count is not None:
            record["offsets"].setdefault(change, count)
        self._settle_group(record, group, change)

    def dismiss(self, tab: str, search: str) -> None:
        """Leave the exploration inspectable and continue from where it started."""
        record, group = self._decidable(tab, search)
        if group["adopted"] is not None:
            raise InvalidAction("This exploration has already been settled.")
        group["dismissed"] = True
        self._settle_group(record, group, group["start"])

    def accepted(self, tab: str, change: str) -> None:
        """The operator's approval produced `change`: it joins this branch and is pending until the reader shows it.

        It replaces the failed tip when the draft retried it, or restarted from the tip's own basis. It is the
        follow-up of a group the operator has just adopted or dismissed. Records how much conversation the tab has
        now, so a tab later opened from this card shares only that."""
        record = self._find(tab)
        record["external"] = False
        entries, tip, draft = record["entries"], record["tip"], record["draft"] or {}
        if draft.get("workspace"):
            self.publications[draft["workspace"]] = change
        self._claim(change)
        last = entries[-1] if entries else {}
        restart = self._failed(record) and tip in self._parents and draft.get("parent") == self._parents[tip]
        if tip is not None and last.get("change") == tip and (draft.get("retry_of") == tip or restart):
            entries[-1] = _entry(change, [*last["prior"], tip])
        elif change not in self._assigned():
            settled = last.get("adopted") or last.get("start")
            if (
                "search" in last
                and (last["adopted"] or last["dismissed"])
                and last["follow_up"] is None
                and draft.get("parent") == settled
            ):
                last["follow_up"] = change
            entries.append(_entry(change))
        record["pending"] = change
        record.pop("failed_inputs", None)
        record.pop("failed_overrides", None)
        record["draft"] = record["undo"] = None
        record.pop("agent_summary", None)
        count = self._count(record["id"])
        if count is not None:
            record["offsets"][change] = count
        self._save()

    def refresh(
        self,
        changes: list[dict[str, Any]],
        reports: list[dict[str, Any]] | None = None,
        dismissed: set[str] | None = None,
    ) -> None:
        """Place what the reader and the explorations show, then adopt pending changes that now exist.

        Known placements always stand. Reported tries join their group, then unplaced changes are taken as a graph in
        id order: an external branch is extended only by an unambiguous only child, anything else starts an external
        branch from its parent. A pending change is adopted once it has an artifact or ends,
        including failures without artifacts. A missing tip keeps its last usable parent."""
        by_id = {c["id"]: c for c in changes}
        before = self._dump()
        if self._fresh or (self.damaged and not self._parents):
            self._fresh, self._lost = False, bool(by_id.keys() - self._assigned())
            # The starter exists only to support an empty project, before the first projection.
            if by_id and len(self._open) == 1 and self._open[0] == _blank(self._active, None, None):
                self._open.clear()
        self._parents.update({c["id"]: c.get("parent") for c in changes})
        for report in reports or []:
            self._report(report, report["id"] in (dismissed or set()))
        for search in dismissed or set():
            found = self._group(search)
            if found is not None and found[1]["adopted"] is None:
                found[1]["dismissed"] = True
        self._discover(changes)
        for record in self._open + self._closed:
            if record["external"] and record["entries"]:
                last = record["entries"][-1]
                record["tip"] = last["change"] if "change" in last else last["adopted"] or last["start"]
            pending = by_id.get(record["pending"])
            if pending is not None and pending.get("interrupted"):
                record["pending"] = None
            elif pending is not None and (pending.get("artifact") or pending.get("outcome") is not None):
                record["tip"], record["pending"] = pending["id"], None
            tip = by_id.get(record["tip"]) if record["tip"] is not None else None
            if tip is None:
                if record["tip"] is not None:
                    record["attempt"] = {
                        "change": record["tip"],
                        "outcome": None,
                        "artifact": False,
                        "missing": True,
                        "parent": record["parent"],
                    }
                record["outcome"] = None
                continue
            record["outcome"] = tip.get("outcome")
            record["interrupted"] = bool(tip.get("interrupted"))
            last = record["entries"][-1] if record["entries"] else {}
            if not record["named"] and not (record["external"] and "search" in last):
                title = f"Branch from {_title(tip)}" if not record["entries"] else _title(tip)
                if title != record.get("suggested"):
                    record["title"] = self._name(title, record)
                    record["suggested"] = title
            usable = self._usable(tip, by_id)
            if usable is not None or tip.get("eligible"):
                record["parent"] = usable
            record["attempt"] = (
                None
                if tip.get("eligible")
                else {
                    "change": tip["id"],
                    "outcome": tip.get("outcome"),
                    "artifact": bool(tip.get("artifact")),
                    "missing": False,
                    "parent": record["parent"],
                }
            )
        self._ensure_active()
        if self._dump() != before:
            self._save()

    # ---- placement -----------------------------------------------------------------------------------------------

    def _report(self, report: dict[str, Any], dismissed: bool) -> None:
        """Link a report's tries to its group, making an external group branch for an unknown search."""
        found = self._group(report["id"])
        if found is None:
            mandate = report.get("mandate") or {}
            goal = str(mandate.get("goal") or "").strip().splitlines()
            group = _group(report["id"], mandate.get("start"))
            title = goal[0][:_TITLE] if goal else report["id"]
            self._external(group["start"], title, [group], archived=dismissed)
        else:
            group = found[1]
        # Missing/stale activity alone cannot establish that a search is over.
        if report.get("ended_at") or report.get("phase") == "interrupted":
            group["finished"] = True
        recorded = {t["number"] for t in group["tries"]}
        for item in report.get("tries") or []:
            change = item.get("change")
            if change is None or item["number"] in recorded:
                continue
            # A protected placement (e.g. a renamed branch) keeps the card. Only its link joins the group.
            attempt = {"number": item["number"], "change": change}
            if not self._claim(change):
                attempt["linked"] = True
            group["tries"].append(attempt)
            recorded.add(item["number"])
        group["tries"].sort(key=lambda t: t["number"])
        if dismissed and group["adopted"] is None:
            group["dismissed"] = True

    def _discover(self, changes: list[dict[str, Any]]) -> None:
        graph = {c["id"]: c for c in changes}
        unplaced = graph.keys() - self._assigned()
        children = Counter(c.get("parent") for c in changes)
        while unplaced:
            ready = sorted(i for i in unplaced if graph[i].get("parent") not in unplaced) or sorted(unplaced)
            for identifier in ready:
                unplaced.discard(identifier)
                change = graph[identifier]
                parent = change.get("parent")
                host = self._owner(parent) if parent else None
                last = host["entries"][-1] if host and host["entries"] else {}
                if (
                    host is not None
                    and host["external"]
                    and any(host is t for t in self._open)
                    and last.get("change") == parent
                    and children[parent] == 1
                ):
                    host["entries"].append(_entry(identifier))
                else:
                    self._external(parent if parent in graph else None, _title(change), [_entry(identifier)])

    def _external(self, basis: str | None, title: str, entries: list[dict[str, Any]], archived: bool = False) -> None:
        record = _blank(uuid.uuid4().hex, None, None)
        record.update(title=self._name(title, record), basis=basis, external=True, entries=entries)
        (self._closed if archived else self._open).append(record)

    def _claim(self, change: str) -> bool:
        """Free `change` for a new placement: true if unplaced or only in an external branch, which gives it up."""
        owner = self._owner(change)
        if owner is None:
            return True
        entry = next((e for e in owner["entries"] if e.get("change") == change), None)
        if not owner["external"] or entry is None:
            return False
        self._drop(owner, entry)
        return True

    def _drop(self, record: dict[str, Any], entry: dict[str, Any]) -> None:
        # A late report can remove the middle of an external chain. Keep the
        # original branch at the tip, and make the disconnected prefix independent.
        index = record["entries"].index(entry)
        before, after = record["entries"][:index], record["entries"][index + 1 :]
        archived = record in self._closed
        keep = archived or record["draft"] is not None or (self._root / record["id"]).exists()
        if after or keep:
            if before:
                self._external(record["basis"], before[-1]["change"], before, archived=archived)
            record["entries"] = after
            record["basis"] = entry.get("change", entry.get("start"))
            if not after:
                record.update(external=False, tip=record["basis"], parent=record["basis"])
        elif before:
            record["entries"] = before
        else:
            self._open.remove(record)

    def _decidable(self, tab: str, search: str) -> tuple[dict[str, Any], dict[str, Any]]:
        record = self._find(tab)
        group = next((e for e in record["entries"] if e.get("search") == search), None)
        if group is None:
            raise InvalidAction("This branch has no such exploration.")
        return record, group

    def _settle_group(self, record: dict[str, Any], group: dict[str, Any], tip: str | None) -> None:
        record["external"] = False
        if record["entries"][-1] is group:
            record.update(tip=tip, parent=tip, outcome=None, attempt=None, interrupted=False)
        self._save()

    def _group(self, search: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        for record in self._open + self._closed:
            for entry in record["entries"]:
                if entry.get("search") == search:
                    return record, entry
        return None

    def _owner(self, change: str) -> dict[str, Any] | None:
        for record in self._open + self._closed:
            if record["pending"] == change:
                return record
            for entry in record["entries"]:
                if change in self._members(entry):
                    return record
        return None

    @staticmethod
    def _members(entry: dict[str, Any]) -> list[str]:
        if "search" in entry:
            return [t["change"] for t in entry["tries"] if not t.get("linked")]
        return [entry["change"], *entry["prior"]]

    def _assigned(self) -> set[str]:
        placed = {r["pending"] for r in self._open + self._closed if r["pending"]}
        for record in self._open + self._closed:
            for entry in record["entries"]:
                placed.update(self._members(entry))
        return placed

    @staticmethod
    def _failed(record: dict[str, Any]) -> bool:
        return record["outcome"] in ("failed", "stopped") or record["interrupted"]

    def _ensure_active(self) -> None:
        if not self._open:
            self._active = self._create(None, None)
        elif self._active not in {t["id"] for t in self._open}:
            self._active = self._open[0]["id"]

    @staticmethod
    def _usable(change: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> str | None:
        """The change itself if eligible as a basis, else the nearest eligible ancestor."""
        seen: set[str] = set()
        current: dict[str, Any] | None = change
        while current is not None and current["id"] not in seen:
            if current.get("eligible"):
                return str(current["id"])
            seen.add(current["id"])
            current = by_id.get(current.get("parent") or "")
        return None

    # ---- records -------------------------------------------------------------------------------------------------

    def _view(self, record: dict[str, Any]) -> dict[str, Any]:
        """The shared Tab shape plus `parent_tab`, `parent` (usable basis) and `attempt` (marker or null).

        `undo` names the draft revision the agent's edit produced; the snapshot itself stays private."""
        draft, undo = record["draft"], record["undo"]
        return {
            "undo": None
            if undo is None or draft is None
            else {
                "draft_id": draft["draft_id"],
                "revision": draft["revision"],
                "summary": undo["summary"],
                "reply_id": undo["reply_id"],
            },
            "id": record["id"],
            "title": record["title"],
            "tip": record["tip"],
            "pending": record["pending"],
            "draft": record["draft"],
            "failed_inputs": list(record.get("failed_inputs", [])),
            "failed_overrides": list(record.get("failed_overrides", [])),
            "replying": False,
            "parent_tab": record["parent_tab"],
            "parent": record["parent"],
            "attempt": record["attempt"],
            "outcome": record.get("outcome"),
            "basis": record["basis"],
            "entries": copy.deepcopy(record["entries"]),
            "external": record["external"],
        }

    def _find_open(self, tab: str) -> dict[str, Any]:
        for record in self._open:
            if record["id"] == tab:
                return record
        raise StudioError(ErrorKind.BRANCH_NOT_FOUND, "There is no such tab.")

    def _find(self, tab: str) -> dict[str, Any]:
        for record in self._open + self._closed:
            if record["id"] == tab:
                return record
        raise StudioError(ErrorKind.BRANCH_NOT_FOUND, "There is no such tab.")

    def _unarchive(self, record: dict[str, Any]) -> None:
        if any(record is t for t in self._closed):
            self._closed = [t for t in self._closed if t is not record]
            self._open.append(record)
            self._mark_deleted(record["id"], False)

    def _create(self, tip: str | None, parent_tab: str | None) -> str:
        tab = uuid.uuid4().hex
        record = _blank(tab, tip, parent_tab)
        if tip is None and (self._open or self._closed):
            record["title"] = "New branch"
        parent = next((t for t in self._open + self._closed if t["id"] == parent_tab), None)
        link: ParentLink | None = None
        if parent is not None:
            count = self._shared(parent, tip)
            if count:
                record["offsets"] = {key: n for key, n in parent["offsets"].items() if n <= count}
                if tip:
                    record["offsets"][tip] = count
                link = ParentLink(thread_id=parent["id"], count=count)
            record["parent"] = tip if tip is not None else parent["parent"]
        else:
            record["parent_tab"] = None
        if link is not None and not self.damaged:
            try:
                write_json_atomically(self._root / tab / "thread.json", new_record(tab, tab, link))
            except OSError:
                logger.warning("Could not store the thread of tab %s", tab)
        record["title"] = self._name(record["title"], record)
        self._open.append(record)
        self._active = tab
        self._save()
        return tab

    def _shared(self, parent: dict[str, Any], tip: str | None) -> int | None:
        """How many records of `parent`'s conversation a tab on `tip` shares: all of it for the parent's own tip or
        no tip, else as many as the parent had when it adopted the nearest known ancestor of `tip`, or none."""
        if tip is None:
            return self._count(parent["id"])
        seen: set[str] = set()
        current: str | None = tip
        while current is not None and current not in seen:
            if current in (parent["tip"], parent["pending"]):
                return self._count(parent["id"])
            if current in parent["offsets"]:
                return int(parent["offsets"][current])
            seen.add(current)
            current = self._parents.get(current)
        return 0

    def _dump(self) -> str:
        return json.dumps([self._open, self._closed, self._parents], sort_keys=True)

    def _count(self, tab: str) -> int | None:
        """How many records the tab's conversation has now, or None if it cannot be read."""
        try:
            return conversation_count(self._root, tab)
        except PrefixUnreadable:
            return None

    def _mark_deleted(self, tab: str, deleted: bool) -> None:
        """Clear the deleted flag an older Studio set on the thread record of an archived tab."""
        try:
            record = record_in(self._root / tab)
            if record is not None and record.deleted != deleted:
                write_json_atomically(self._root / tab / "thread.json", record.model_copy(update={"deleted": deleted}))
        except (PrefixUnreadable, OSError):
            logger.warning("Could not update the thread record of tab %s", tab)

    def _load(self) -> None:
        """Read the index. A missing file means no tabs yet; an unreadable or invalid one is never touched: the
        tabs then exist only in memory and `damaged` is set."""
        path = self._state / _FILE
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            self._fresh = True
            return
        except OSError:
            self._damage(path)
            return
        try:
            index = _Index.model_validate_json(raw)
            data = json.loads(raw)
        except ValueError:  # pydantic's ValidationError is one
            self._damage(path)
            return
        ids = [t.id for t in index.tabs + index.closed]
        if len(ids) != len(set(ids)):
            self._damage(path)
            return
        self._open, self._closed = list(data["tabs"]), list(data["closed"])
        claimed: set[str] = set()
        for record in self._open + self._closed:
            if "entries" not in record:
                # Keep the original tab identity and use its known offsets and parent chain.
                chain: list[str] = []
                cursor = record["pending"] or record["tip"]
                while cursor and cursor not in claimed:
                    if record["parent_tab"] and cursor not in record["offsets"] and cursor != record["pending"]:
                        break
                    chain.append(cursor)
                    claimed.add(cursor)
                    cursor = index.parents.get(cursor)
                record["basis"] = cursor
                record["entries"] = [_entry(change) for change in reversed(chain)]
            for key, value in _blank(record["id"], None, None).items():
                record.setdefault(key, value)
        self._active, self._parents = index.active, dict(index.parents)
        self.publications = dict(index.publications)

    def _damage(self, path: Path) -> None:
        self.damaged = True
        self._unreadable = str(IndexProblem(path, "tab index"))

    def _save(self) -> None:
        if self.damaged:
            return
        data = {
            "active": self._active,
            "tabs": self._open,
            "closed": self._closed,
            "parents": self._parents,
            "publications": self.publications,
        }
        write_bytes_atomically(self._state / _FILE, (json.dumps(data) + "\n").encode())
