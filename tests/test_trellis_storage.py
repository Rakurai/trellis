"""What Trellis keeps and where: conversations, unsent drafts and attachments in `.trellis/` of the project, nothing in
`.git/trellis-studio/`, and every card and result the same when `.trellis/` is gone."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path

from branch_support import card_with_workflow, exchange
from card_support import agent_writes, draft_arguments, open_card
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import PNG, attach, entries, state_root

StartServer = Callable[..., Studio]


def files_under(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def test_conversations_drafts_and_attachments_live_in_trellis_and_an_earlier_git_folder_is_neither_read_nor_changed(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    earlier = project / ".git" / "trellis-studio" / "threads" / "old"
    earlier.mkdir(parents=True)
    record = {"format": 1, "thread_id": "old", "branch": "main", "session_id": "s", "session_established": True}
    (earlier / "thread.json").write_text(json.dumps(record))
    (earlier / "turns.jsonl").write_text(exchange("1", "An earlier conversation", "2026-12-01T10:00:00Z"))
    kept = files_under(project / ".git" / "trellis-studio")
    agent = FakeAgent()
    studio = start_server(project, agent)

    assert entries(studio.http) == []
    attached = attach(studio.http).json()
    agent_writes(studio, agent, draft_arguments())
    studio.stop()

    assert (state_root(project) / "attachments" / attached["id"] / "pose.png").read_bytes() == PNG
    (thread,) = (state_root(project) / "threads").iterdir()
    assert json.loads((thread / "thread.json").read_text())["branch"] == "main"
    assert (thread / "turns.jsonl").is_file() and (thread / "card.json").is_file()
    assert files_under(project / ".git" / "trellis-studio") == kept


def test_nothing_trellis_stores_holds_a_project_path_from_optimus(start_server: StartServer, tmp_path: Path) -> None:
    project = make_project(tmp_path / "project")
    agent = FakeAgent()
    studio = start_server(project, agent)
    attach(studio.http)
    agent_writes(studio, agent, draft_arguments())
    studio.stop()

    stored = files_under(state_root(project))

    assert stored
    assert not [name for name, content in stored.items() if str(project).encode() in content]


def test_reopening_without_trellis_leaves_every_card_and_result_unchanged(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "line\n")
    first_agent = FakeAgent()
    first = start_server(project, first_agent)
    agent_writes(first, first_agent, draft_arguments())
    cards = first.http.get("/api/project/branches/main/history").json()
    tree = [branch["name"] for branch in first.http.get("/api/project/branches").json()["branches"]]
    assert open_card(first.http) is not None and entries(first.http)
    first.stop()
    shutil.rmtree(state_root(project))

    second = start_server(project, FakeAgent())

    assert second.http.get("/api/project/branches/main/history").json() == cards
    assert [branch["name"] for branch in second.http.get("/api/project/branches").json()["branches"]] == tree
    assert open_card(second.http) is None and entries(second.http) == []
