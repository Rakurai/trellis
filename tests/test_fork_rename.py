"""Renaming a fork, through real routes, real Git and real files, with the engine a substitute process and the Studio
Agent runtime a fake. A rename changes the title in `fork.json` and nothing else; a refused title changes nothing; a
title equal to the one shown changes and announces nothing. The contract is in `fork_support`.
"""

import logging
from collections.abc import Callable

import pytest

from attempt_support import record_of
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

StartServer = Callable[..., Studio]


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


@pytest.mark.parametrize(
    "title",
    ["", "   ", "x" * 81],
    ids=["empty", "blank", "too-long"],
)
def test_a_refused_title_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, title: str
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        fork_id = make_fork(studio, "request-0001", finish_attempt(studio, engine, version))
        before = (snapshot(state_dir(baseline.path)), refs_of(baseline.path))
        caplog.set_level(logging.DEBUG)
        caplog.clear()

        refused = put_title(studio, fork_id, title)

        assert error_of(refused)[:2] == (422, "fork_title_invalid")
        assert (snapshot(state_dir(baseline.path)), refs_of(baseline.path)) == before
        assert listed(studio)[0]["title"] == get_fork(studio, fork_id).json()["title"]


def test_renaming_a_fork_that_does_not_exist_is_refused(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        refused = put_title(studio, fork_id_for("request-0001"), "A title")

        assert error_of(refused)[:2] == (404, "fork_not_found")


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
