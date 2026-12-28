"""Operations are offered only where Optimus's `status` lists them (PRD B2). A branch that does not list `change` can
still be drafted on, but its draft cannot be submitted."""

from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, draft_arguments, edit_draft, form_of, open_card, submit, wait_for_state
from clo_support import FakeClo
from conftest import git, make_project
from contract_documents import branch_document, project_document
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]


def test_a_draft_on_a_branch_that_does_not_list_change_is_kept_and_not_submitted(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    git(project, "branch", "locked", "main")
    fake_clo.script(
        status=project_document(
            project,
            [
                branch_document("main", actions=("change", "integrate")),
                branch_document("locked", actions=("explore", "discard")),
            ],
        )
    )
    agent = FakeAgent()
    studio = start_server(project, agent)
    agent_writes(studio, agent, draft_arguments(change="Make it red"), "locked")
    card = open_card(studio.http, "locked")
    assert card is not None
    assert edit_draft(studio.http, form_of(card, change="Make it blue"), "locked").status_code == 200

    refused = submit(studio.http, "locked")

    assert refused.status_code == 409
    assert fake_clo.calls("clo", "change") == []
    kept = open_card(studio.http, "locked")
    assert kept is not None and (kept["state"], kept["change"]) == ("draft", "Make it blue")

    agent_writes(studio, agent, draft_arguments(change="Make it green"))
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)
    assert len(fake_clo.calls("clo", "change")) == 1
