"""Exercise the change request, active card, recovery and refusals through the Studio routes."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from card_support import (
    agent_writes,
    draft_arguments,
    edit_draft,
    form_of,
    open_card,
    submit,
    uploaded,
    wait_for_state,
)
from clo_support import FakeClo, wait_until
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]

FIXTURES = Path(__file__).parent / "fixtures" / "caller"
CONTEXT = "The reference shows a lighthouse"
NEW_ROW = {
    "question_id": None,
    "kind_id": "dominant_style",
    "text": "Which style?",
    "value": None,
    "every_image": False,
}


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path]:
    agent = FakeAgent()
    project = make_project(tmp_path / "project")
    return start_server(project, agent), agent, project


def draft(studio: Studio, agent: FakeAgent, **fields: object) -> dict[str, Any]:
    agent_writes(studio, agent, draft_arguments(context=CONTEXT, **fields))
    card = open_card(studio.http)
    assert card is not None
    return card


def refused_card(studio: Studio) -> dict[str, Any]:
    """The open card once Optimus's refusal has come back: a draft again that carries it."""
    wait_until(lambda: (open_card(studio.http) or {}).get("refusal") is not None, "Optimus's refusal to reach the card")
    card = open_card(studio.http)
    assert card is not None
    return card


def change_error() -> dict[str, Any]:
    """`error-change-abandoned.json` as a `fail` step of the fake: its code, category, stage, words and `lesson`."""
    document = json.loads((FIXTURES / "error-change-abandoned.json").read_text())
    keep = ("code", "message", "category", "stage", "guidance", "lesson", "last_durable")
    return {"do": "fail", **{key: document[key] for key in keep}}


def test_approve_and_go_sends_the_edited_request_and_locks_the_accepted_card(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    ((reference, reference_path),) = uploaded(studio, project, "lighthouse.png")
    card = draft(studio, agent, files=[{"attachment_id": reference, "input": "reference_image"}])
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    form = form_of(card, change="Paint it blue", context="Keep the sky", sample_count=3, rows=[*rows, NEW_ROW])
    assert edit_draft(studio.http, form).status_code == 200
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])

    approved = submit(studio.http)
    fake_clo.wait_until_holding()

    assert approved.status_code == 202
    (call,) = fake_clo.calls("clo", "change")
    argv, request = call["argv"], call["request"]
    assert isinstance(argv, list) and argv[:1] == ["change"] and "--request" in argv
    assert isinstance(request, dict)
    assert {key: value for key, value in request.items() if key != "rubric_edits"} == {
        "branch": "main",
        "instruction": form["change"],
        "context": form["context"],
        "sample_count": 3,
        "inputs": {"reference_image": [reference_path]},
    }
    (edit,) = request["rubric_edits"]
    assert edit["definition"]["kind_id"] == NEW_ROW["kind_id"]
    assert edit["definition"]["text"] == NEW_ROW["text"]
    assert fake_clo.calls("clo", "optimize") == []
    running = open_card(studio.http)
    assert running is not None and running["state"] == "running" and running["started_at"] is not None
    assert (running["change"], running["context"], running["sample_count"]) == ("Paint it blue", "Keep the sky", 3)
    assert len(running["rows"]) == 6 and running["refusal"] is None
    edited = edit_draft(studio.http, form_of(running, change="Make it blue"))
    cancelled = studio.http.delete("/api/project/branches/main/card")
    again = submit(studio.http)
    assert [(r.status_code, r.json()["error"]["kind"]) for r in (edited, cancelled, again)] == [
        (409, "card_running"),
        (409, "card_running"),
        (409, "run_active"),
    ]
    assert agent_writes(studio, agent, draft_arguments(change="Changed")).refused
    assert studio.http.get("/api/project/branches").json()["run"]["branch"] == "main"
    fake_clo.release()
    wait_for_state(studio.http, None)
    assert len(fake_clo.calls("clo", "change")) == 1


def test_a_change_optimus_refuses_comes_back_in_its_words_the_draft_stays_editable_and_can_be_sent_again(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    draft(studio, agent)
    fake_clo.script(change=[change_error()])
    expected = json.loads((FIXTURES / "error-change-abandoned.json").read_text())

    assert submit(studio.http).status_code == 202

    card = refused_card(studio)
    assert card["state"] == "draft" and card["change"] == "Make it red"
    assert card["refusal"]["message"] == expected["message"]
    assert card["refusal"]["code"] == expected["code"]
    assert edit_draft(studio.http, form_of(card, change="Match 1024 in both stages")).status_code == 200
    edited = open_card(studio.http)
    assert edited is not None and edited["refusal"] is None
    fake_clo.script()
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)
    requests = [call["request"] for call in fake_clo.calls("clo", "change")]
    assert [r["instruction"] for r in requests if isinstance(r, dict)] == ["Make it red", "Match 1024 in both stages"]


def test_stop_reports_the_interruption_and_clears_the_running_state(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    draft(studio, agent)
    fake_clo.script(change=[{"do": "hold"}])
    submit(studio.http).raise_for_status()
    fake_clo.wait_until_holding()

    stopped = studio.http.post("/api/project/branches/main/card/stop")

    assert stopped.status_code == 202
    card = refused_card(studio)
    assert card["refusal"]["code"] == "INTERRUPTED"
    assert studio.http.get("/api/project/branches").json()["run"] is None


def test_a_reopened_studio_finds_a_change_it_did_not_start_still_running_and_then_done(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    first, agent, project = started(start_server, tmp_path)
    draft(first, agent)
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])
    submit(first.http).raise_for_status()
    fake_clo.wait_until_holding()
    first.stop()

    second = start_server(project, FakeAgent())

    running = open_card(second.http)
    assert running is not None and running["state"] == "running"
    assert second.http.get("/api/project/branches").json()["run"]["branch"] == "main"
    assert submit(second.http).status_code == 409
    fake_clo.release()
    wait_for_state(second.http, None)
    assert len(fake_clo.calls("clo", "change")) == 1
    (finished,) = second.http.get("/api/project/branches/main/history").json()["items"]
    assert (finished["request"], finished["state"]) == ("Make it red", "finished")
    assert finished["runs"][0]["samples"][0]["files"]
