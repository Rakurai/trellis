"""A damaged fork record is a failure and not an absence (slice #198, R4), through real routes and real files, with the
engine a substitute process and the Studio Agent runtime a fake. The contract is in `fork_support`.

A `fork.json` that exists but cannot be read or validated is named in words, logged once by its fork id without raw
text, and never rewritten, so a retry of the fork command cannot bypass the same-request, different-source check. The
project and the other forks stay usable and listed. A directory with no record keeps slice #170's behavior (see
`test_fork_identity`).
"""

import logging
from collections.abc import Callable
from pathlib import Path

import pytest

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from conftest import git
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    error_of,
    finish_another_attempt,
    finish_attempt,
    fork_directory,
    fork_id_for,
    fork_ref,
    fork_send,
    get_fork,
    list_forks,
    listed,
    make_fork,
    post_fork,
    put_title,
    record_path,
    refs_of,
    snapshot,
)

PLANTED = "DAMAGED-RECORD-TEXT-9d2f"
RAW = ("Errno", "fatal:", "ValidationError", "validation error", "Traceback", "JSONDecodeError", PLANTED)


def damage_truncated(project: Path, fork_id: str) -> None:
    record_path(project, fork_id).write_text('{"format": 1, "request_id": "' + PLANTED)


def damage_wrong_shape(project: Path, fork_id: str) -> None:
    record_path(project, fork_id).write_text('{"format": 1, "title": "' + PLANTED + '"}')


def damage_unreadable(project: Path, fork_id: str) -> None:
    path = record_path(project, fork_id)
    path.unlink()
    path.mkdir()


def damage_another_forks_record(project: Path, fork_id: str) -> None:
    other = record_path(project, fork_id_for("request-0001"))
    record_path(project, fork_id).write_bytes(other.read_bytes())


DAMAGE: list[Callable[[Path, str], None]] = [
    damage_truncated,
    damage_wrong_shape,
    damage_unreadable,
    damage_another_forks_record,
]


def assert_words(text: str, fork_id: str, project: Path) -> None:
    assert fork_id in text and len(text.split()) >= 6
    assert not any(raw in text for raw in RAW) and str(project) not in text


@pytest.mark.parametrize("damage", DAMAGE, ids=lambda function: function.__name__.removeprefix("damage_"))
def test_a_damaged_record_is_named_in_words_everywhere_it_is_addressed_and_is_never_rewritten(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    damage: Callable[[Path, str], None],
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    healthy, damaged = fork_id_for("request-0001"), fork_id_for("request-0002")
    caplog.set_level(logging.DEBUG)
    with open_studio(baseline.path, engine, agent=agent) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        other_attempt = finish_another_attempt(baseline, studio, engine)
        make_fork(studio, "request-0001", attempt_id)
        make_fork(studio, "request-0002", attempt_id)
        damage(baseline.path, damaged)
        before = snapshot(fork_directory(baseline.path, damaged))
        refs = refs_of(baseline.path)
        caplog.clear()

        refusals = [
            get_fork(studio, damaged),
            studio.get(f"{FORKS}/{damaged}/conversation"),
            fork_send(studio, damaged, "Anyone there"),
            put_title(studio, damaged, "A new title"),
            studio.put("/api/project/location", json={"location": f"forks/{damaged}"}),
            studio.get(f"{FORKS}/{damaged}/proposal/versions"),
            post_fork(studio, "request-0002", attempt_id),
            post_fork(studio, "request-0002", other_attempt),
        ]

        for refusal in refusals:
            status, kind, message = error_of(refusal)
            assert (status, kind) == (500, "fork_damaged")
            assert_words(message, damaged, baseline.path)
        assert snapshot(fork_directory(baseline.path, damaged)) == before
        assert refs_of(baseline.path) == refs
        assert agent.requests == []
        assert not any(raw in caplog.text for raw in RAW) and all(record.exc_info is None for record in caplog.records)

        shown = list_forks(studio)
        assert shown.status_code == 200
        by_id = {entry["fork_id"]: entry for entry in shown.json()["forks"]}
        assert by_id[healthy]["state"] == "ready"
        assert by_id[damaged]["state"] == "damaged" and set(by_id[damaged]) == {"state", "fork_id", "words"}
        assert_words(by_id[damaged]["words"], damaged, baseline.path)
        assert [entry["fork_id"] for entry in shown.json()["forks"]] == [healthy, damaged]
        assert not any(raw in shown.text for raw in RAW)
        assert snapshot(fork_directory(baseline.path, damaged)) == before


def test_the_project_and_the_other_forks_stay_usable_beside_a_damaged_one(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    agent = FakeAgent()
    healthy, damaged = fork_id_for("request-0001"), fork_id_for("request-0002")
    with open_studio(baseline.path, engine, agent=agent) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        make_fork(studio, "request-0001", attempt_id)
        make_fork(studio, "request-0002", attempt_id)
        damage_truncated(baseline.path, damaged)

        assert get_fork(studio, healthy).status_code == 200
        assert studio.get(f"{FORKS}/{healthy}/conversation").status_code == 200
        assert fork_send(studio, healthy, "Still here").status_code == 202
        assert put_title(studio, healthy, "Healthy fork").status_code == 200
        assert studio.put("/api/project/location", json={"location": f"forks/{healthy}"}).status_code == 200
        assert studio.get(f"/api/project/attempts/{attempt_id}").status_code == 200
        third = post_fork(studio, "request-0003", attempt_id)
        assert third.status_code == 200
        assert [entry["state"] for entry in listed(studio)] == ["ready", "ready", "damaged"]
        assert [entry["fork_id"] for entry in listed(studio)][-1] == damaged

    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get("/api/studio").status_code == 200
        assert get_fork(reopened, healthy).json()["title"] == "Healthy fork"
        assert error_of(get_fork(reopened, damaged))[:2] == (500, "fork_damaged")


def test_repairing_the_record_makes_the_fork_usable_again_and_a_damaged_one_is_logged_once_per_run(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    version = baseline.commit()
    damaged = fork_id_for("request-0001")
    caplog.set_level(logging.INFO)
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        make_fork(studio, "request-0001", attempt_id)
        good = record_path(baseline.path, damaged).read_bytes()
        damage_truncated(baseline.path, damaged)
        caplog.clear()

        for _ in range(3):
            list_forks(studio)
            get_fork(studio, damaged)
        logged = [record.getMessage() for record in caplog.records if record.name == "trellis_studio"]
        assert sum(damaged in message for message in logged) == 1

        record_path(baseline.path, damaged).write_bytes(good)

        assert get_fork(studio, damaged).status_code == 200
        assert [entry["state"] for entry in listed(studio)] == ["ready"]
        assert git(baseline.path, "rev-parse", fork_ref(damaged))
