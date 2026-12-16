"""Renaming a fork (slice #198, R2 and R3), through real routes, real Git and real files, with the engine a substitute
process and the Studio Agent runtime a fake. The contract is in `fork_support`.

- A rename changes the title in `fork.json` and nothing else: not the identifier, address, origin, thread, proposal
  line, session or conversation positions. The fork view, its conversation, the list and the stored record all show it.
- A refused title says why in words and changes nothing. A title equal to the one shown succeeds and changes and
  announces nothing. Simultaneous renames leave one valid record. A write that cannot be made is a failure in words.
- The fork and its origin reopen from their addresses after a rename and a restart, and the project root returns to the
  last viewed fork.
"""

import logging
import os
import stat
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    error_of,
    finish_attempt,
    fork_converse,
    fork_directory,
    fork_entries,
    fork_id_for,
    forked_after_one_exchange,
    get_fork,
    listed,
    make_fork,
    put_title,
    record_path,
    refs_of,
    snapshot,
    state_dir,
    stored_record,
)
from studio_server import Studio
from test_baseline_restart import record_of

StartServer = Callable[..., Studio]
RAW = ("Errno", "fatal:", "ValidationError", "validation error", "Traceback")


def test_a_rename_changes_the_title_alone_and_leaves_every_other_byte_of_the_fork_and_the_project(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        fork_id, attempt_id, _ = forked_after_one_exchange(baseline, engine, studio, agent)
        fork_converse(studio, agent, fork_id, 3, "Make it calmer")
        view = get_fork(studio, fork_id).json()
        conversation = studio.get(f"{FORKS}/{fork_id}/conversation").json()
        directory = fork_directory(baseline.path, fork_id)
        before_files = {name: item for name, item in snapshot(directory).items() if name != "fork.json"}
        before_record = stored_record(baseline.path, fork_id)
        before_elsewhere = (
            refs_of(baseline.path),
            record_of(baseline, attempt_id).read_bytes(),
            snapshot(state_dir(baseline.path) / "threads" / "integration"),
        )

        renamed = put_title(studio, fork_id, "  Warmer palette  ")

        assert renamed.status_code == 200
        assert renamed.json() == {**view, "title": "Warmer palette"}
        assert get_fork(studio, fork_id).json() == renamed.json()
        after_conversation = studio.get(f"{FORKS}/{fork_id}/conversation").json()
        assert after_conversation == {**conversation, "title": "Warmer palette"}
        assert [entry for entry in listed(studio) if entry["fork_id"] == fork_id][0]["title"] == "Warmer palette"
        assert fork_entries(studio, fork_id) == conversation["entries"]
    assert stored_record(baseline.path, fork_id) == {**before_record, "title": "Warmer palette"}
    assert {name: item for name, item in snapshot(directory).items() if name != "fork.json"} == before_files
    assert (
        refs_of(baseline.path),
        record_of(baseline, attempt_id).read_bytes(),
        snapshot(state_dir(baseline.path) / "threads" / "integration"),
    ) == before_elsewhere


def test_a_title_of_exactly_the_bound_is_accepted_in_characters_and_the_stored_title_is_trimmed(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        fork_id = make_fork(studio, "request-0001", finish_attempt(studio, engine, version))

        accepted = put_title(studio, fork_id, " " + "é" * 80 + " ")

        assert accepted.status_code == 200
        assert accepted.json()["title"] == "é" * 80
    assert stored_record(baseline.path, fork_id)["title"] == "é" * 80


@pytest.mark.parametrize(
    "title",
    ["", "   ", "x" * 81, "two\nlines", "tab\there", "bell\x07"],
    ids=["empty", "blank", "too-long", "newline", "tab", "control"],
)
def test_a_refused_title_says_why_in_words_and_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, title: str
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        fork_id = make_fork(studio, "request-0001", finish_attempt(studio, engine, version))
        before = (snapshot(state_dir(baseline.path)), refs_of(baseline.path))
        caplog.set_level(logging.DEBUG)
        caplog.clear()

        refused = put_title(studio, fork_id, title)

        status, kind, message = error_of(refused)
        assert (status, kind) == (422, "fork_title_invalid")
        assert len(message.split()) >= 5
        assert not any(text in message for text in RAW) and str(baseline.path) not in message
        if len(title) > 80:
            assert "80" in message
        assert (snapshot(state_dir(baseline.path)), refs_of(baseline.path)) == before
        assert listed(studio)[0]["title"] == get_fork(studio, fork_id).json()["title"]


def test_renaming_a_fork_that_does_not_exist_is_refused_in_words(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        refused = put_title(studio, fork_id_for("request-0001"), "A title")

        status, kind, message = error_of(refused)
        assert (status, kind) == (404, "fork_not_found")
        assert len(message.split()) >= 4


def test_a_rename_is_announced_and_one_to_the_same_title_changes_and_announces_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, start_server: StartServer
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as seeding:
        attempt_id = finish_attempt(seeding, engine, version)
    studio = start_server(baseline.path)
    body = {"request_id": "request-0001", "attempt_id": attempt_id}
    first = fork_id_for("request-0001")
    second = fork_id_for("request-0002")

    with studio.events() as stream:
        assert stream.next_event()[0] == "ready"
        created = studio.http.post(FORKS, json=body)
        assert stream.next_event() == ("fork", {"fork_id": first})
        title = created.json()["title"]
        record = record_path(baseline.path, first)
        stored = (record.read_bytes(), record.stat().st_mtime_ns)

        assert studio.http.put(f"{FORKS}/{first}/title", json={"title": f"  {title} "}).status_code == 200
        assert (record.read_bytes(), record.stat().st_mtime_ns) == stored
        renamed = studio.http.put(f"{FORKS}/{first}/title", json={"title": "Warmer palette"})
        assert renamed.status_code == 200
        assert stream.next_event() == ("fork", {"fork_id": first})

        studio.http.put(f"{FORKS}/{first}/title", json={"title": "Warmer palette"}).raise_for_status()
        studio.http.post(FORKS, json={**body, "request_id": "request-0002"}).raise_for_status()
        assert stream.next_event() == ("fork", {"fork_id": second})

    with studio.events() as reconnected:
        assert reconnected.next_event()[0] == "ready"
        assert studio.http.get(f"{FORKS}/{first}").json() == renamed.json()


def test_simultaneous_renames_leave_one_valid_record_that_every_view_shows(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    titles = [f"Title {number}" for number in range(8)]
    together = threading.Barrier(len(titles))
    with open_studio(baseline.path, engine) as studio:
        fork_id = make_fork(studio, "request-0001", finish_attempt(studio, engine, version))
        before = stored_record(baseline.path, fork_id)
        names = sorted(path.name for path in fork_directory(baseline.path, fork_id).iterdir())

        def rename(title: str) -> int:
            together.wait()
            return put_title(studio, fork_id, title).status_code

        with ThreadPoolExecutor(len(titles)) as pool:
            statuses = [future.result(30) for future in [pool.submit(rename, title) for title in titles]]

        assert statuses == [200] * len(titles)
        winner = stored_record(baseline.path, fork_id)["title"]
        assert winner in titles
        assert get_fork(studio, fork_id).json()["title"] == winner
        assert listed(studio)[0]["title"] == winner
        assert studio.get(f"{FORKS}/{fork_id}/conversation").json()["title"] == winner
    assert stored_record(baseline.path, fork_id) == {**before, "title": winner}
    assert sorted(path.name for path in fork_directory(baseline.path, fork_id).iterdir()) == names


@pytest.mark.skipif(os.geteuid() == 0, reason="a read-only directory does not stop the superuser")
def test_a_rename_that_cannot_be_written_fails_in_words_keeps_the_title_and_the_retry_works(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        fork_id = make_fork(studio, "request-0001", finish_attempt(studio, engine, version))
        before = get_fork(studio, fork_id).json()
        directory = fork_directory(baseline.path, fork_id)
        caplog.set_level(logging.DEBUG)
        caplog.clear()
        directory.chmod(stat.S_IRUSR | stat.S_IXUSR)
        try:
            refused = put_title(studio, fork_id, "Warmer palette")
        finally:
            directory.chmod(stat.S_IRWXU)

        status, kind, message = error_of(refused)
        assert (status, kind) == (500, "fork_write_failed")
        assert len(message.split()) >= 4
        assert not any(text in message for text in RAW) and str(baseline.path) not in message
        assert not any(text in caplog.text for text in RAW)
        assert all(record.exc_info is None for record in caplog.records)
        assert get_fork(studio, fork_id).json() == before

        assert put_title(studio, fork_id, "Warmer palette").status_code == 200


def test_the_fork_and_its_origin_reopen_after_a_rename_and_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = make_fork(studio, "request-0001", attempt_id)
        assert put_title(studio, fork_id, "Warmer palette").status_code == 200
        assert studio.put("/api/project/location", json={"location": f"forks/{fork_id}"}).status_code == 200

    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get("/api/studio").json()["location"] == f"forks/{fork_id}"
        view = get_fork(reopened, fork_id).json()
        assert (view["fork_id"], view["link"], view["title"]) == (fork_id, f"/forks/{fork_id}", "Warmer palette")
        assert view["origin"] == {"attempt_id": attempt_id, "link": f"/results/{attempt_id}"}
        assert reopened.get(f"/api/project/attempts/{attempt_id}").json()["link"] == view["origin"]["link"]
        assert reopened.get(f"{FORKS}/{fork_id}/conversation").json()["title"] == "Warmer palette"
        assert [(entry["fork_id"], entry["title"]) for entry in listed(reopened)] == [(fork_id, "Warmer palette")]

        assert put_title(reopened, fork_id, "Cooler palette").status_code == 200
        assert get_fork(reopened, fork_id).json()["fork_id"] == fork_id
