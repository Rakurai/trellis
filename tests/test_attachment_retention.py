"""An attachment a retained card names stays where it is, whatever happens to the conversations and cards that used it,
and no document Trellis stores holds a path Optimus supplied (story criterion 11). `change.out` and `change.err` are
Optimus's raw output and are kept as it printed them."""

from collections.abc import Callable
from pathlib import Path

from branch_support import card_with_workflow, integration_branch, thread_directories
from card_support import agent_writes, draft_arguments, submit, uploaded, wait_for_state
from clo_support import FakeClo, optimize, wait_until
from conftest import make_project
from contract_documents import World, branch_document, project_document, script
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries, send, state_root

StartServer = Callable[..., Studio]
BRANCH = "integrate-red"
OPTIMUS_ROOT = Path("/optimus-says/project")
RAW_OUTPUT = ("change.out", "change.err")


def test_an_attachment_a_retained_card_names_stays_put_and_no_stored_document_holds_a_path_optimus_supplied(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    card_with_workflow(project, "main", "base\n")
    integration_branch(project, BRANCH, "3" * 40)
    optimize(project, BRANCH)
    agent = FakeAgent()
    studio = start_server(project, agent)
    ((reference, path),) = uploaded(studio, project, "lighthouse.png")
    kept = Path(path).read_bytes()
    world = World(tmp_path / "work")
    retained = world.iteration("i1", inputs={"reference_image": [path]})
    status = project_document(
        OPTIMUS_ROOT,
        [branch_document("main", actions=("change", "integrate")), branch_document(BRANCH)],
    )
    fake_clo.script(status=status, documents={**script({"main": [retained]}), "page_size": 20})
    assert send(studio.http, "Look at this", BRANCH, [reference]).status_code == 202
    agent.reply(1).complete()
    wait_until(lambda: entries(studio.http, BRANCH)[-1]["state"] == "completed", "the reply to finish")
    approved = studio.http.post(f"/api/project/branches/{BRANCH}/approve")

    agent_writes(studio, agent, draft_arguments(files=[{"attachment_id": reference, "input": "reference_image"}]))
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)

    assert approved.status_code == 200
    assert f"thread-{BRANCH}" not in thread_directories(project) and len(thread_directories(project)) == 1
    history = studio.http.get("/api/project/branches/main/history").json()
    assert history["items"][0]["inputs"] == {"reference_image": [path]}
    assert Path(path).read_bytes() == kept
    assert [p for p in (state_root(project) / "attachments").rglob("*") if p.is_file()] == [Path(path)]
    stored = {
        found: found.read_text(errors="replace")
        for found in state_root(project).rglob("*")
        if found.is_file() and "attachments" not in found.parts and found.name not in RAW_OUTPUT
    }
    assert any(found.name == "change.request.json" for found in stored)
    held = [found.name for found, text in stored.items() if str(OPTIMUS_ROOT.parent) in text or str(world.root) in text]
    assert held == []
