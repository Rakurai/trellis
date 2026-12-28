"""An uploaded input a submitted card names is kept as uploaded, so a later conversation can read it and a new draft can
supply the same file again (story criterion 11)."""

from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, draft_arguments, submit, uploaded, wait_for_state
from clo_support import FakeClo, wait_until
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries, send, state_root

StartServer = Callable[..., Studio]


def test_an_input_a_submitted_card_names_is_still_the_uploaded_file_a_later_conversation_reads_and_a_draft_reuses(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    agent = FakeAgent()
    studio = start_server(project, agent)
    ((reference, path),) = uploaded(studio, project, "lighthouse.png")
    kept = Path(path).read_bytes()
    supplied = [{"attachment_id": reference, "input": "reference_image"}]
    agent_writes(studio, agent, draft_arguments(files=supplied))
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)

    assert send(studio.http, "Use that reference again", "main", [reference]).status_code == 202
    reply = agent.reply(2)
    read = reply.call("read_attachment", {"id": reference, "offset": None})
    reply.call("write_card", draft_arguments(files=supplied, change="Again"))
    reply.complete()
    wait_until(lambda: entries(studio.http)[-1]["state"] == "completed", "the reply to finish")
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)

    assert read.image is not None and read.image.data == kept
    first, second = (call["request"] for call in fake_clo.calls("clo", "change"))
    assert isinstance(first, dict) and isinstance(second, dict)
    assert first["inputs"] == second["inputs"] == {"reference_image": [path]}
    assert Path(path).read_bytes() == kept
    assert [p for p in (state_root(project) / "attachments").rglob("*") if p.is_file()] == [Path(path)]
