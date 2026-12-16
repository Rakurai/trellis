"""The turn log's crash and corruption handling, below what the routes can observe."""

import asyncio
from pathlib import Path

import pytest

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.thread import IntegrationThread

MESSAGE = '{"kind":"operator_message","id":"m1","text":"hi","sent_at":"2026-12-14T10:00:00Z"}\n'
START = '{"kind":"reply_started","reply_id":"r1","message_id":"m1","started_at":"2026-12-14T10:00:01Z"}\n'
DELTA = '{"kind":"text_delta","reply_id":"r1","text":"Hel"}\n'


def make_thread(tmp_path: Path, log: str) -> IntegrationThread:
    directory = tmp_path / "threads" / "integration"
    directory.mkdir(parents=True)
    (directory / "turns.jsonl").write_text(log)
    return IntegrationThread(directory, tmp_path / "agent", None)


def test_a_torn_final_record_is_ignored_and_its_reply_is_partial(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    thread = make_thread(tmp_path, MESSAGE + START + DELTA + '{"kind":"text_delta","reply_id":"r1","te')

    view = asyncio.run(thread.view())

    assert view.revision == 3
    assert [(e.kind, getattr(e, "state", None), e.text) for e in view.entries] == [
        ("operator", None, "hi"),
        ("agent", "partial", "Hel"),
    ]
    assert "torn final record" in caplog.text
    assert (tmp_path / "threads" / "integration" / "turns.jsonl").read_text() == MESSAGE + START + DELTA


def test_a_malformed_record_before_the_end_is_a_visible_failure_not_a_shorter_thread(tmp_path: Path) -> None:
    thread = make_thread(tmp_path, MESSAGE + "not json\n" + START)

    with pytest.raises(StudioError) as failure:
        asyncio.run(thread.view())

    assert failure.value.kind == ErrorKind.THREAD_UNREADABLE
