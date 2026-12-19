"""The write-free read of the first records of a thread's turn log, below what the routes can observe."""

import asyncio
import json
import os
from pathlib import Path

import pytest

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.thread import PrefixHeld, PrefixUnreadable, Thread, ThreadView, read_prefix

MESSAGE = '{"kind":"operator_message","id":"m1","text":"hi","sent_at":"2026-12-14T10:00:00Z"}\n'
START = '{"kind":"reply_started","reply_id":"r1","message_id":"m1","started_at":"2026-12-14T10:00:01Z"}\n'
DELTA = '{"kind":"text_delta","reply_id":"r1","text":"Hel"}\n'
END = '{"kind":"reply_completed","reply_id":"r1"}\n'
TORN = '{"kind":"text_delta","reply_id":"r1","te'


def log_in(tmp_path: Path, text: str) -> Path:
    directory = tmp_path / "source"
    directory.mkdir()
    (directory / "turns.jsonl").write_text(text)
    return directory


def test_the_prefix_is_the_verbatim_first_lines_and_a_torn_tail_and_the_files_are_left_untouched(
    tmp_path: Path,
) -> None:
    directory = log_in(tmp_path, MESSAGE + START + DELTA + END + TORN)
    os.utime(directory / "turns.jsonl", ns=(1_000_000_000, 1_000_000_000))
    before = ((directory / "turns.jsonl").read_bytes(), (directory / "turns.jsonl").stat().st_mtime_ns)

    found = read_prefix(directory, 3)

    assert isinstance(found, PrefixHeld)
    assert [line.decode() for line in found.lines] == [MESSAGE, START, DELTA]
    assert [record.kind for record in found.records] == ["operator_message", "reply_started", "text_delta"]
    assert ((directory / "turns.jsonl").read_bytes(), (directory / "turns.jsonl").stat().st_mtime_ns) == before
    assert [path.name for path in directory.iterdir()] == ["turns.jsonl"]


def test_a_prefix_reaching_a_torn_tail_is_unreadable_and_leaves_the_log_alone(tmp_path: Path) -> None:
    directory = log_in(tmp_path, MESSAGE + START + DELTA + TORN)

    with pytest.raises(PrefixUnreadable):
        read_prefix(directory, 4)

    assert (directory / "turns.jsonl").read_text().endswith(TORN)


def test_a_prefix_of_nothing_never_opens_the_log_and_a_missing_log_has_no_prefix_beyond_it(tmp_path: Path) -> None:
    directory = tmp_path / "absent"

    with pytest.raises(PrefixUnreadable):
        read_prefix(directory, 2)
    assert read_prefix(directory, 0) == PrefixHeld([], [])
    assert not directory.exists()


def test_a_malformed_record_inside_the_prefix_is_unreadable_and_one_after_it_is_not(tmp_path: Path) -> None:
    directory = log_in(tmp_path, MESSAGE + "not json\n" + START)

    with pytest.raises(PrefixUnreadable):
        read_prefix(directory, 2)
    found = read_prefix(directory, 1)

    assert isinstance(found, PrefixHeld) and [line.decode() for line in found.lines] == [MESSAGE]


def test_a_record_that_fits_no_reply_inside_the_prefix_is_unreadable(tmp_path: Path) -> None:
    directory = log_in(tmp_path, MESSAGE + DELTA)

    with pytest.raises(PrefixUnreadable):
        read_prefix(directory, 2)


def test_a_log_that_cannot_be_read_is_unreadable(tmp_path: Path) -> None:
    directory = tmp_path / "source"
    (directory / "turns.jsonl").mkdir(parents=True)

    with pytest.raises(PrefixUnreadable):
        read_prefix(directory, 1)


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

    assert (view.parent, view.shared, view.revision) == ("main", 4, 5)
    assert [(e.kind, e.text) for e in view.entries] == [("operator", "hi"), ("agent", "Hel"), ("operator", "mine")]


def test_a_branch_made_from_a_branch_inherits_through_it_and_a_cut_in_a_reply_folds_as_partial(tmp_path: Path) -> None:
    write_thread(tmp_path, "root", "main", MESSAGE + START + DELTA + END)
    write_thread(tmp_path, "middle", "a", "", ("root", 3))
    leaf = write_thread(tmp_path, "leaf", "b", "", ("middle", 3))

    view = view_of(leaf, tmp_path, "b")

    assert (view.parent, view.shared, view.revision) == ("a", 3, 3)
    assert [(e.kind, getattr(e, "state", None), e.text) for e in view.entries] == [
        ("operator", None, "hi"),
        ("agent", "partial", "Hel"),
    ]


def test_a_parent_that_cannot_give_its_prefix_names_the_branch_and_directory_that_cannot_be_read(
    tmp_path: Path,
) -> None:
    write_thread(tmp_path, "parent", "main", MESSAGE)
    child = write_thread(tmp_path, "child", "red", "", ("parent", 5))

    with pytest.raises(StudioError) as failure:
        view_of(child, tmp_path, "red")

    assert failure.value.kind is ErrorKind.THREAD_UNREADABLE
    assert "threads/child" in str(failure.value) and "red" in str(failure.value)
