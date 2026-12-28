"""What Trellis keeps and where: conversations, unsent drafts and attachments are Studio state in `.trellis/`, and every
card and result is the same when `.trellis/` is gone."""

import shutil
from collections.abc import Callable
from pathlib import Path

from branch_support import card_with_workflow
from card_support import agent_writes, draft_arguments, open_card
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries, state_root

StartServer = Callable[..., Studio]


def test_reopening_without_trellis_leaves_every_card_and_result_unchanged(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "line\n")
    first_agent = FakeAgent()
    first = start_server(project, first_agent)
    agent_writes(first, first_agent, draft_arguments())
    cards = first.http.get("/api/project/branches/main/history").json()
    assert cards["items"] and cards["items"][0]["runs"][0]["samples"][0]["files"]
    tree = [branch["name"] for branch in first.http.get("/api/project/branches").json()["branches"]]
    assert open_card(first.http) is not None and entries(first.http)
    first.stop()
    shutil.rmtree(state_root(project))

    second = start_server(project, FakeAgent())

    assert second.http.get("/api/project/branches/main/history").json() == cards
    assert [branch["name"] for branch in second.http.get("/api/project/branches").json()["branches"]] == tree
    assert open_card(second.http) is None and entries(second.http) == []
