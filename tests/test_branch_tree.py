"""The branch tree comes from Optimus's `status` and nothing else: with no Git in the project and a `git` that records
every call, the studio opens it, shows each branch's origin, the default branch and each current workflow, and gives
each listed branch its own conversation. `status` is read when the project opens and after the studio's own change."""

import json
import os
import stat
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest

from branch_support import branch_named
from card_support import agent_writes, draft_arguments, submit, wait_for_state
from clo_support import FakeClo, wait_until
from conftest import make_project
from contract_documents import World, branch_document, project_document
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import attach, branch_path, entries, send

StartServer = Callable[..., Studio]


@pytest.fixture
def git_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A `git` ahead of the real one on the search path that records its arguments and fails, so any read of Git by the
    studio (or by anything it runs) shows in the log. The fake `clo` does not call Git for a scripted `status`."""
    directory = tmp_path / "git-bin"
    directory.mkdir()
    log = tmp_path / "git-calls.log"
    shim = directory / "git"
    shim.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\nexit 99\n')
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")
    return log


def unmanaged_project(tmp_path: Path, fake_clo: FakeClo) -> Path:
    """A folder with no Git and no files, which Optimus reports as a project with a tree of three branches."""
    folder = tmp_path / "project"
    folder.mkdir()
    branches = [
        branch_document("trunk", current="i7", actions=("change", "integrate")),
        branch_document("warmer", current="i3", origin=("trunk", "i2")),
        branch_document("sketch", current=None, origin=("warmer", "i3")),
    ]
    empty: dict[str, list[object]] = {"trunk": [], "warmer": [], "sketch": []}
    fake_clo.script(status=project_document(folder, branches, default="trunk"), documents={"branches": empty})
    return folder


def test_the_tree_is_what_status_reports_and_the_studio_runs_no_git_to_show_it(
    start_server: StartServer, fake_clo: FakeClo, git_calls: Path, tmp_path: Path
) -> None:
    folder = unmanaged_project(tmp_path, fake_clo)
    studio = start_server(folder, FakeAgent())

    listed = studio.http.get("/api/project/branches").json()
    again = studio.http.get("/api/project/branches").json()

    assert listed == again
    assert listed["default_branch"] == "trunk"
    assert [branch["name"] for branch in listed["branches"]] == ["trunk", "warmer", "sketch"]
    tree = {b["name"]: (b["origin"], b["current"], b["default"]) for b in listed["branches"]}
    assert tree == {
        "trunk": (None, "i7", True),
        "warmer": ({"branch": "trunk", "iteration": "i2"}, "i3", False),
        "sketch": ({"branch": "warmer", "iteration": "i3"}, None, False),
    }
    assert studio.http.get("/api/project/branches/warmer/history").json()["items"] == []
    assert entries(studio.http, "trunk") == []
    attach(studio.http, branch="warmer").raise_for_status()
    assert send(studio.http, "Warmer light", branch="warmer").status_code == 202
    assert not git_calls.exists(), f"the studio ran git: {git_calls.read_text() if git_calls.exists() else ''}"
    assert not (folder / ".git").exists()
    assert len(fake_clo.calls("clo", "status")) == 1


def test_each_listed_branch_has_its_own_conversation_and_one_status_does_not_list_is_not_found(
    start_server: StartServer, fake_clo: FakeClo, git_calls: Path, tmp_path: Path
) -> None:
    folder = unmanaged_project(tmp_path, fake_clo)
    agent = FakeAgent()
    studio = start_server(folder, agent)

    assert send(studio.http, "On trunk", branch="trunk").status_code == 202
    agent.reply(1).complete()
    assert send(studio.http, "On warmer", branch="warmer").status_code == 202
    agent.reply(2).complete()
    def finished(branch: str) -> bool:
        return entries(studio.http, branch)[-1]["state"] == "completed"

    for branch in ("trunk", "warmer"):
        wait_until(partial(finished, branch), f"the reply on {branch} to finish")

    records = [json.loads(path.read_text()) for path in sorted((folder / ".trellis" / "threads").glob("*/thread.json"))]
    assert sorted(record["branch"] for record in records) == ["trunk", "warmer"]
    assert len({record["thread_id"] for record in records}) == 2
    for name in ("card", "thread"):
        missing = studio.http.get(f"{branch_path('nowhere')}/{name}")
        assert (missing.status_code, missing.json()["error"]["kind"]) == (404, "branch_not_found")
    assert send(studio.http, "Nowhere", branch="nowhere").status_code == 404
    assert not git_calls.exists()


def test_status_is_read_when_the_project_opens_and_again_when_the_studios_own_change_ends(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    project = make_project(tmp_path / "project")
    studio = start_server(project, agent)
    assert len(fake_clo.calls("clo", "status")) == 1
    assert branch_named(studio.http, "main")["current"] is None
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])
    agent_writes(studio, agent, draft_arguments())

    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()
    assert branch_named(studio.http, "main")["running"] is True
    fake_clo.release()
    wait_for_state(studio.http, None)

    made = json.loads((fake_clo.directory / "made.json").read_text())["iterations"]["main"][-1]["id"]
    wait_until(lambda: branch_named(studio.http, "main")["current"] == made, "the tree to show the new current")
    assert len(fake_clo.calls("clo", "status")) > 1


def test_an_operation_already_running_on_open_is_shown_without_a_local_process(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    running = {"operation": "change", "on": "i1", "can_stop": False}
    status = project_document(folder, [branch_document("main", actions=())], running=running)
    item = World(tmp_path / "work").running("i1")
    fake_clo.script(status=status, documents={"branches": {"main": [item]}})
    studio = start_server(folder)

    listed = studio.http.get("/api/project/branches").json()

    assert listed["activity"] == {"branch": "main", "operation": "change", "on": "i1"}
    assert listed["branches"][0]["running"]
    assert listed["run"] is None
