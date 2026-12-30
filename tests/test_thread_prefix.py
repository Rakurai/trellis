"""The write-free read of the first records of a thread's turn log, below what the routes can observe."""

import asyncio
import json
from pathlib import Path

from trellis_studio.thread import Thread, ThreadView, conversation_count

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


def test_a_branch_made_from_a_branch_inherits_through_it_and_a_cut_in_a_reply_folds_as_partial(tmp_path: Path) -> None:
    later = MESSAGE.replace('"m1"', '"m2"').replace("hi", "later")
    write_thread(tmp_path, "root", "main", MESSAGE + START + DELTA + END + later)
    write_thread(tmp_path, "middle", "a", "", ("root", 3))
    own = MESSAGE.replace('"m1"', '"c1"').replace("hi", "mine")
    leaf = write_thread(tmp_path, "leaf", "b", own, ("middle", 3))

    view = view_of(leaf, tmp_path, "b")

    assert (view.parent, view.shared, view.revision) == ("a", 2, 4)
    assert [(e.kind, getattr(e, "state", None), e.text) for e in view.entries] == [
        ("operator", None, "hi"),
        ("agent", "partial", "Hel"),
        ("operator", None, "mine"),
    ]


def test_a_conversation_counts_what_it_inherits_and_its_own_complete_records(tmp_path: Path) -> None:
    write_thread(tmp_path, "root", "main", MESSAGE + START + DELTA + END)
    own = MESSAGE.replace('"m1"', '"c1"')
    write_thread(tmp_path, "leaf", "b", own + own.replace('"c1"', '"c2"')[:-1], ("root", 3))

    assert conversation_count(tmp_path, "leaf") == 4
