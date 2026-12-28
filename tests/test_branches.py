"""Branches made from cards and deleted: the names Git accepts, the refusals, and the conversation a new branch reads
from its parent without copying it."""

from collections.abc import Callable
from pathlib import Path

from branch_support import (
    branch_named,
    card_with_workflow,
    create_branch,
    exchange,
    thread_directories,
    write_log,
)
from card_support import open_card, submit, wait_for_state
from clo_support import FakeClo
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import state_root, thread

StartServer = Callable[..., Studio]


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, Path, str]:
    project = make_project(tmp_path / "project")
    sha = card_with_workflow(project, "main", "line\n")
    return start_server(project, FakeAgent()), project, sha


def test_a_branch_is_made_from_a_card_with_a_draft_experiment_and_a_bad_name_or_card_is_refused_in_words(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, project, sha = started(start_server, tmp_path)

    refused = {name: create_branch(studio.http, name, sha) for name in ("bad name", "a..b", "-x", "main")}
    missing = create_branch(studio.http, "red", "0" * 40)
    made = create_branch(studio.http, "try/red", sha)

    assert {name: (r.status_code, r.json()["error"]["kind"]) for name, r in refused.items()} == {
        "bad name": (422, "invalid_branch_name"),
        "a..b": (422, "invalid_branch_name"),
        "-x": (422, "invalid_branch_name"),
        "main": (409, "branch_exists"),
    }
    assert (missing.status_code, missing.json()["error"]["kind"]) == (404, "card_not_found")
    assert git(project, "branch", "--list", "red") == ""
    assert made.status_code == 201 and made.json()["name"] == "try/red"
    assert git(project, "rev-parse", "try/red") == sha
    draft = open_card(studio.http, "try/red")
    assert draft is not None and (draft["kind"], draft["state"], draft["integrates"]) == ("experiment", "draft", None)
    assert branch_named(studio.http, "try/red")["approvable"] is False


def test_a_branch_cannot_be_deleted_while_it_runs_or_when_it_is_main_and_then_it_goes_with_its_thread(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, project, sha = started(start_server, tmp_path)
    create_branch(studio.http, "red", sha).raise_for_status()
    fake_clo.script(optimize=[{"do": "hold"}])
    submit(studio.http, "red").raise_for_status()
    fake_clo.wait_until_holding()

    main = studio.http.delete("/api/project/branches/main")
    running = studio.http.delete("/api/project/branches/red")
    fake_clo.release()
    wait_for_state(studio.http, "failed", "red")
    removed = studio.http.delete("/api/project/branches/red")

    assert [(r.status_code, r.json()["error"]["kind"]) for r in (main, running)] == [(409, "branch_protected")] * 2
    assert removed.status_code == 204 and git(project, "branch", "--list", "red") == ""
    gone = studio.http.get("/api/project/branches/red/history")
    assert thread_directories(project) == []
    assert (gone.status_code, gone.json()["error"]["kind"], gone.json()["error"]["optimus"]["code"]) == (
        422,
        "record_refused",
        "NOT_FOUND",
    )


def test_a_new_branch_reads_its_parents_conversation_up_to_the_cards_time_and_nothing_is_copied(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    sha = card_with_workflow(project, "main", "line\n")
    before, after = "2020-01-01T00:00:00Z", "2099-01-01T00:00:00Z"
    write_log(project, "parent", exchange("m1", "before the card", before) + exchange("m2", "after it", after))
    studio = start_server(project, FakeAgent())
    parent = state_root(project) / "threads/parent"
    parent_before = [(p.name, p.read_bytes()) for p in sorted(parent.iterdir())]

    create_branch(studio.http, "red", sha).raise_for_status()
    view = thread(studio.http, "red")

    assert (view["parent"], view["shared"], view["revision"]) == ("main", 2, 3)
    assert [e["text"] for e in view["entries"]] == ["before the card", ""]  # type: ignore[attr-defined]
    assert [(p.name, p.read_bytes()) for p in sorted(parent.iterdir())] == parent_before
    child = next(p for p in thread_directories(project) if p != "parent")
    assert not (state_root(project) / "threads" / child / "turns.jsonl").exists()


def test_a_deleted_branchs_conversation_stays_readable_for_the_child_that_uses_it_until_the_child_goes(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, project, sha = started(start_server, tmp_path)
    create_branch(studio.http, "red", sha).raise_for_status()
    red = next(p for p in thread_directories(project))
    log = state_root(project) / "threads" / red / "turns.jsonl"
    log.write_text(exchange("m1", "red idea", "2020-01-01T00:00:00Z"))
    create_branch(studio.http, "blue", sha, parent="red").raise_for_status()

    assert studio.http.delete("/api/project/branches/red").status_code == 204
    kept = thread(studio.http, "blue")
    again = create_branch(studio.http, "red", sha)
    fresh = thread(studio.http, "red")
    studio.http.delete("/api/project/branches/blue").raise_for_status()
    studio.http.delete("/api/project/branches/red").raise_for_status()

    assert (kept["parent"], kept["shared"]) == ("red", 2)
    assert again.status_code == 201 and fresh["entries"] == []
    assert thread_directories(project) == []
