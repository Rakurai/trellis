"""The write-free read of the first records of a thread's turn log, below what the routes can observe."""

import asyncio
import json
from pathlib import Path

from trellis_studio.thread import Thread, ThreadView

MESSAGE = '{"kind":"operator_message","id":"m1","text":"hi","sent_at":"2026-12-14T10:00:00Z"}\n'
START = '{"kind":"reply_started","reply_id":"r1","message_id":"m1","started_at":"2026-12-14T10:00:01Z"}\n'
DELTA = '{"kind":"text_delta","reply_id":"r1","text":"Hel"}\n'
END = '{"kind":"reply_completed","reply_id":"r1"}\n'


def write_thread(root: Path, thread_id: str, branch: str, log: str, parent: tuple[str, int] | None = None) -> Path:
    directory = root / thread_id
    directory.mkdir(parents=True)
    link = None if parent is None else {"thread_id": parent[0], "count": parent[1]}
    record = {"format": 1, "thread_id": thread_id, "branch": branch, "session_id": "s", "session_established": True}
    (directory / "thread.json").write_text(json.dumps({**record, "parent": link}))
    (directory / "turns.jsonl").write_text(log)
    return directory


def view_of(directory: Path, tmp_path: Path, branch: str) -> ThreadView:
    return asyncio.run(Thread(directory, tmp_path / "agent", None, branch=branch).view())


def test_a_branch_reads_the_first_entries_of_its_parent_and_then_its_own_and_the_parents_later_ones_stay_out(
    tmp_path: Path,
) -> None:
    other = MESSAGE.replace('"m1"', '"m2"').replace("hi", "later")
    write_thread(tmp_path, "parent", "main", MESSAGE + START + DELTA + END + other)
    child = write_thread(tmp_path, "child", "red", MESSAGE.replace('"m1"', '"c1"').replace("hi", "mine"), ("parent", 4))

    view = view_of(child, tmp_path, "red")

    assert (view.parent, view.shared, view.revision) == ("main", 2, 5)
    assert [(e.kind, e.text) for e in view.entries] == [("operator", "hi"), ("agent", "Hel"), ("operator", "mine")]


def test_a_branch_made_from_a_branch_inherits_through_it_and_a_cut_in_a_reply_folds_as_partial(tmp_path: Path) -> None:
    write_thread(tmp_path, "root", "main", MESSAGE + START + DELTA + END)
    write_thread(tmp_path, "middle", "a", "", ("root", 3))
    leaf = write_thread(tmp_path, "leaf", "b", "", ("middle", 3))

    view = view_of(leaf, tmp_path, "b")

    assert (view.parent, view.shared, view.revision) == ("a", 2, 3)
    assert [(e.kind, getattr(e, "state", None), e.text) for e in view.entries] == [
        ("operator", None, "hi"),
        ("agent", "partial", "Hel"),
    ]


