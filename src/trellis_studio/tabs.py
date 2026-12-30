"""The operator's tabs: which changes they are working on, their drafts, and each tab's conversation thread.

A tab's identity is local to Studio. Its conversation is the thread of the same id, in `threads/<tab>` under the
state directory (thread id and branch are both the tab id). A tab opened from another tab shares that tab's first
records through a `ParentLink`, so closing a tab never deletes its thread files: a child may still read them.
"""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, StrictInt

from trellis_studio.atomic_file import write_bytes_atomically, write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError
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


class IndexProblem(ValueError):
    """A stored index (tabs or workspaces) exists but cannot be read as valid. It is never replaced or rewritten.

    The message names the file and says how to recover; it carries no parser text."""

    def __init__(self, path: Path, what: str) -> None:
        super().__init__(
            f"The {what} file {path} cannot be read or is not valid, so Studio will not change it. "
            "Correct it, or move it aside to start with none; its contents are untouched."
        )
        self.path = path


class _Record(BaseModel):
    """What a stored tab record must hold. Unknown keys are allowed and kept: the raw dicts are what is saved."""

    model_config = ConfigDict(extra="allow", strict=True)

    id: str
    title: str
    tip: str | None
    pending: str | None
    draft: dict[str, Any] | None
    parent_tab: str | None
    parent: str | None
    attempt: dict[str, Any] | None
    offsets: dict[str, StrictInt]
    outcome: str | None = None


class _Index(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    active: str
    tabs: list[_Record]
    closed: list[_Record]
    parents: dict[str, str | None] = {}


def _blank(tab: str, tip: str | None, parent_tab: str | None) -> dict[str, Any]:
    return {
        "id": tab,
        "title": "New change" if tip is None else tip,
        "tip": tip,
        "pending": None,
        "draft": None,
        "parent_tab": parent_tab,
        "parent": tip,
        "attempt": None,
        "outcome": None,
        "offsets": {},
    }


def _title(change: dict[str, Any]) -> str:
    source = (change.get("submission") or {}).get("source") or {}
    text = change.get("summary") or (change.get("submission") or {}).get("summary") or source.get("instruction")
    if isinstance(text, str) and text.strip():
        line = text.strip().splitlines()[0]
        return line if len(line) <= _TITLE else line[: _TITLE - 1] + "\u2026"
    return str(change["id"])


class Tabs:
    """Persistent tab state in `<state>/tabs.json`, with thread directories in `<state>/threads/<tab>`.

    Closed tabs are kept (without their draft being shown) so that `open` of the same card restores them and
    so their conversation, which open children may share, stays on disk."""

    def __init__(self, state: Path) -> None:
        self._state = state
        self._root = state / "threads"
        self._open: list[dict[str, Any]] = []
        self._closed: list[dict[str, Any]] = []
        self._active = ""
        self._parents: dict[str, str | None] = {}
        self._load()
        if not self._open:
            self._active = self._create(None, None)
        elif self._active not in {t["id"] for t in self._open}:
            self._active = self._open[0]["id"]

    @property
    def active(self) -> str:
        return self._active

    def directory(self, tab: str) -> Path:
        """The tab's thread directory, `<state>/threads/<tab>`."""
        return self._root / str(self._find(tab)["id"])

    def views(self) -> list[dict[str, Any]]:
        return [self._view(t) for t in self._open]

    def get(self, tab: str) -> dict[str, Any]:
        return self._view(self._find(tab))

    def select(self, tab: str) -> None:
        self._active = self._find(tab)["id"]
        self._save()

    def open(self, tip: str | None, parent_tab: str | None = None) -> str:
        """Open a tab on change `tip` and select it; return its id.

        Without `parent_tab`, a tab already open on `tip` is selected, else a closed one is restored. With it, a new
        tab is made whose conversation starts as the parent's up to where the parent adopted `tip` (all of it when
        `tip` is None or is the parent's current tip), so an earlier card splits earlier. When the parent never adopted
        `tip` itself (Apply of an ancestor), the nearest known ancestor of `tip` that it did adopt sets the split."""
        if parent_tab is None and tip is not None:
            for tab in self._open:
                if tab["tip"] == tip or tab["pending"] == tip:
                    self._active = tab["id"]
                    self._save()
                    return str(tab["id"])
            for tab in reversed(self._closed):
                if tab["tip"] == tip and tab["parent_tab"] is None:
                    self._closed.remove(tab)
                    self._open.append(tab)
                    self._mark_deleted(tab["id"], False)
                    self._active = tab["id"]
                    self._save()
                    return str(tab["id"])
        self._active = self._create(tip, parent_tab)
        return self._active

    def close(self, tab: str) -> None:
        """Remove the tab from view, keeping its record and thread files. The last tab is replaced by a blank one."""
        record = self._find(tab)
        index = self._open.index(record)
        self._open.remove(record)
        self._closed.append(record)
        self._mark_deleted(record["id"], True)
        if not self._open:
            self._active = self._create(None, None)
            return
        if self._active == record["id"]:
            self._active = self._open[min(index, len(self._open) - 1)]["id"]
        self._save()

    def draft(self, tab: str, value: dict[str, Any] | None) -> None:
        self._find(tab)["draft"] = value
        self._save()

    def accepted(self, tab: str, change: str) -> None:
        """The operator's approval produced `change`: it is pending until the reader shows it, and the draft ends.

        Records how much conversation the tab has now, so a tab later opened from this card shares only that."""
        record = self._find(tab)
        record["pending"] = change
        record["draft"] = None
        count = self._count(record["id"])
        if count is not None:
            record["offsets"][change] = count
        self._save()

    def refresh(self, changes: list[dict[str, Any]]) -> None:
        """Adopt pending changes that now exist and update each tip's title, usable parent and attempt marker.

        A pending change is adopted once it has an artifact or has ended, including a failure with no artifact.
        A tip the reader no longer shows stays, with its last usable parent, so it can still be inspected."""
        by_id = {c["id"]: c for c in changes}
        before = self._dump()
        self._parents.update({c["id"]: c.get("parent") for c in changes})
        for record in self._open:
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
            record["title"] = _title(tip)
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
        if self._dump() != before:
            self._save()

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

    def _view(self, record: dict[str, Any]) -> dict[str, Any]:
        """The shared Tab shape plus `parent_tab`, `parent` (usable basis) and `attempt` (marker or null)."""
        return {
            "id": record["id"],
            "title": record["title"],
            "tip": record["tip"],
            "pending": record["pending"],
            "draft": record["draft"],
            "replying": False,
            "parent_tab": record["parent_tab"],
            "parent": record["parent"],
            "attempt": record["attempt"],
            "outcome": record.get("outcome"),
        }

    def _find(self, tab: str) -> dict[str, Any]:
        for record in self._open:
            if record["id"] == tab:
                return record
        raise StudioError(ErrorKind.BRANCH_NOT_FOUND, "There is no such tab.")

    def _create(self, tip: str | None, parent_tab: str | None) -> str:
        tab = uuid.uuid4().hex
        record = _blank(tab, tip, parent_tab)
        parent = next((t for t in self._open if t["id"] == parent_tab), None)
        link: ParentLink | None = None
        if parent is not None:
            count = self._shared(parent, tip)
            if count:
                record["offsets"] = {key: n for key, n in parent["offsets"].items() if n <= count}
                if tip:
                    record["offsets"][tip] = count
                link = ParentLink(thread_id=parent["id"], count=count)
            record["parent"] = tip if tip is not None else parent["parent"]
            record["title"] = "New change" if tip is None else tip
        else:
            record["parent_tab"] = None
        if link is not None:
            try:
                write_json_atomically(self._root / tab / "thread.json", new_record(tab, tab, link))
            except OSError:
                logger.warning("Could not store the thread of tab %s", tab)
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
        """Flag the thread record so its files are known to be kept for children only."""
        try:
            record = record_in(self._root / tab)
            if record is not None and record.deleted != deleted:
                write_json_atomically(self._root / tab / "thread.json", record.model_copy(update={"deleted": deleted}))
        except (PrefixUnreadable, OSError):
            logger.warning("Could not update the thread record of tab %s", tab)

    def _load(self) -> None:
        """Read the index. A missing file means no tabs yet; an unreadable or invalid one is never touched and
        refuses to open with `IndexProblem`."""
        path = self._state / _FILE
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return
        except OSError:
            raise IndexProblem(path, "tab index") from None
        try:
            index = _Index.model_validate_json(raw)
            data = json.loads(raw)
        except ValueError:  # pydantic's ValidationError is one
            raise IndexProblem(path, "tab index") from None
        ids = [t.id for t in index.tabs + index.closed]
        if len(ids) != len(set(ids)):
            raise IndexProblem(path, "tab index")
        self._open, self._closed = list(data["tabs"]), list(data["closed"])
        self._active, self._parents = index.active, dict(index.parents)

    def _save(self) -> None:
        data = {"active": self._active, "tabs": self._open, "closed": self._closed, "parents": self._parents}
        write_bytes_atomically(self._state / _FILE, (json.dumps(data) + "\n").encode())
