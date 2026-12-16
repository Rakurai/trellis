"""The project lists its forks (slice #198, R1 and the server side of R5), through real routes and real files, with the
engine a substitute process. The contract is in `fork_support`.

- The list holds each fork's title, origin and status words, links it at `/forks/<fork_id>`, and agrees with the fork's
  own view. Its order is stable: oldest first, so a new fork appends and moves no other entry.
- It is read from the records on disk each time, so a fork made or renamed after an earlier read, or before a restart,
  is in it. Reading it writes nothing.
- A directory with no record is not a fork and is not listed.
"""

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from fork_support import (
    date_record,
    finish_attempt,
    fork_id_for,
    get_fork,
    list_forks,
    listed,
    make_fork,
    put_title,
    snapshot,
    state_dir,
)

OLDER = "2026-12-01T09:00:00Z"
NEWER = "2026-12-02T09:00:00Z"


def test_a_project_with_no_forks_lists_none(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        shown = list_forks(studio)

    assert (shown.status_code, shown.json()) == (200, {"forks": []})


def test_each_fork_is_listed_with_its_title_origin_and_status_in_words_oldest_first(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    first, second = fork_id_for("request-0001"), fork_id_for("request-0002")
    assert first != second
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        make_fork(studio, "request-0001", attempt_id)
        make_fork(studio, "request-0002", attempt_id)
        # The record order the ids give is the opposite of the creation order the records say.
        older, newer = sorted((first, second), reverse=True)
        date_record(baseline.path, older, OLDER)
        date_record(baseline.path, newer, NEWER)

        entries = listed(studio)

        assert [entry["fork_id"] for entry in entries] == [older, newer]
        for entry in entries:
            view = get_fork(studio, entry["fork_id"]).json()
            assert entry["state"] == "ready"
            assert entry["link"] == f"/forks/{entry['fork_id']}"
            assert entry["origin"] == {"attempt_id": attempt_id, "link": f"/results/{attempt_id}"}
            assert entry["title"] == view["title"] and attempt_id[:8] in entry["title"]
            assert entry["status"] == "idle" and view["status"] == "idle"
            assert "idle" in entry["status_words"].lower()
            assert entry["status_words"] == view["status_words"]
        assert listed(studio) == entries


def test_a_fork_made_or_renamed_after_a_read_is_in_the_next_one_and_the_list_survives_a_restart(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        first = make_fork(studio, "request-0001", attempt_id)
        assert [entry["fork_id"] for entry in listed(studio)] == [first]

        second = make_fork(studio, "request-0002", attempt_id)
        assert put_title(studio, first, "Warmer palette").status_code == 200
        entries = listed(studio)

        assert {entry["fork_id"]: entry["title"] for entry in entries}[first] == "Warmer palette"
        assert {entry["fork_id"] for entry in entries} == {first, second}
    with open_studio(baseline.path, engine) as reopened:
        assert listed(reopened) == entries


def test_reading_the_list_writes_nothing(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        make_fork(studio, "request-0001", attempt_id)
        before = snapshot(state_dir(baseline.path))

        for _ in range(3):
            assert list_forks(studio).status_code == 200

        assert snapshot(state_dir(baseline.path)) == before


def test_a_directory_with_no_record_is_not_listed_and_the_forks_beside_it_are(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    orphan = state_dir(baseline.path) / "threads" / "left-behind"
    orphan.mkdir(parents=True)
    (orphan / "turns.jsonl").write_bytes(b"")
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        fork_id = make_fork(studio, "request-0001", attempt_id)

        assert [entry["fork_id"] for entry in listed(studio)] == [fork_id]
