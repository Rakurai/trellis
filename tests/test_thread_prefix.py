"""The write-free read of the first records of a thread's turn log, below what the routes can observe."""

import asyncio
import os
from pathlib import Path

import pytest

from trellis_studio.thread import PrefixHeld, PrefixUnreadable, Thread, read_prefix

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


def test_a_cut_in_the_middle_of_a_reply_folds_as_a_partial_reply(tmp_path: Path) -> None:
    directory = log_in(tmp_path, MESSAGE + START + DELTA + END)
    found = read_prefix(directory, 3)
    assert isinstance(found, PrefixHeld)
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / "turns.jsonl").write_bytes(b"".join(found.lines))

    view = asyncio.run(Thread(copy, tmp_path / "agent", None, thread_id="fabc", title="A fork").fork_view())

    assert (view.id, view.title, view.revision) == ("fabc", "A fork", 3)
    assert [(e.kind, getattr(e, "state", None), getattr(e, "text", None)) for e in view.entries] == [
        ("operator", None, "hi"),
        ("agent", "partial", "Hel"),
    ]


def test_an_unreadable_fork_thread_names_its_own_directory(tmp_path: Path) -> None:
    directory = log_in(tmp_path, "not json\n")
    thread = Thread(directory, tmp_path / "agent", None, thread_id="fabc", title="A fork")

    with pytest.raises(Exception) as failure:
        asyncio.run(thread.view())

    assert "threads/fabc" in str(failure.value) and "A fork" in str(failure.value)


DIVIDER = (
    '{"kind":"fork_divider","origin_attempt_id":"abc123","position":{"kind":"at_revision","revision":3},'
    '"prefix":{"kind":"copied","records":3}}\n'
)


def test_a_divider_folds_into_an_entry_with_its_origin_and_words_and_belongs_to_no_reply(tmp_path: Path) -> None:
    directory = log_in(tmp_path, MESSAGE + START + DELTA + DIVIDER)

    view = asyncio.run(Thread(directory, tmp_path / "agent", None, thread_id="fabc", title="A fork").fork_view())

    divider = view.entries[-1].model_dump(mode="json")
    assert view.revision == 4
    assert divider["kind"] == "fork_divider"
    assert divider["origin"] == {"attempt_id": "abc123", "link": "/results/abc123"}
    assert divider["position"] == {"kind": "at_revision", "revision": 3}
    assert divider["prefix"]["kind"] == "copied" and divider["prefix"]["records"] == 3 and divider["prefix"]["words"]


def test_the_integration_view_never_carries_a_divider(tmp_path: Path) -> None:
    directory = log_in(tmp_path, DIVIDER)

    with pytest.raises(Exception, match="fork divider"):
        asyncio.run(Thread(directory, tmp_path / "agent", None).view())
