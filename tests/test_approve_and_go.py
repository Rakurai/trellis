"""Approve & Go through the real routes with the fake `clo`: the request the form stands for is validated and sent to
`clo change`, the card is read-only while Optimus works and gives way to its commit, and a refusal comes back in
Optimus's words with the card editable.

The expected request is spelled from Optimus's caller contract and fixtures (`request-change.json`). Optimus's own
documents are replayed from `tests/fixtures/caller` (`error-change-abandoned.json`). The mapping is recorded in
`docs/stories/editable-change-draft/notes.md` ("Slice 3 design decisions")."""

import json
import os
import signal
from collections.abc import Callable
from pathlib import Path
from typing import Any

from card_support import (
    agent_writes,
    draft_arguments,
    edit_draft,
    form_of,
    new_commits,
    open_card,
    submit,
    uploaded,
    wait_for_state,
)
from clo_support import FakeClo, wait_until
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries, send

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


def test_approve_and_go_sends_the_request_optimus_validated_and_the_card_is_read_only_until_its_commit_lands(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    ((reference, reference_path),) = uploaded(studio, project, "lighthouse.png")
    card = draft(studio, agent, files=[{"attachment_id": reference, "input": "reference_image"}])
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    assert edit_draft(studio.http, form_of(card, sample_count=3, rows=[*rows, NEW_ROW])).status_code == 200
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])

    approved = submit(studio.http)
    fake_clo.wait_until_holding()

    assert approved.status_code == 202
    (call,) = fake_clo.calls("clo", "change")
    argv, request = call["argv"], call["request"]
    assert isinstance(argv, list) and argv[:1] == ["change"] and "--request" in argv
    assert isinstance(request, dict)
    assert request == fake_clo.calls("clo", "validate")[-1]["request"]
    assert {key: value for key, value in request.items() if key != "rubric_edits"} == {
        "branch": "main",
        "instruction": "Make it red",
        "context": CONTEXT,
        "sample_count": 3,
        "inputs": {"reference_image": [reference_path]},
    }
    (edit,) = request["rubric_edits"]
    assert (edit["op"], edit["target"], edit["definition"]["kind_id"]) == ("add", "question", "dominant_style")
    assert fake_clo.calls("clo", "optimize") == []
    running = open_card(studio.http)
    assert running is not None and running["state"] == "running" and running["started_at"] is not None
    assert (running["change"], running["context"], running["sample_count"]) == ("Make it red", CONTEXT, 3)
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
    assert new_commits(project) == 1 and len(fake_clo.calls("clo", "change")) == 1
    assert git(project, "status", "--porcelain") == ""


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
    assert card["refusal"] == {
        "code": "CHANGE_ABANDONED",
        "category": "abandonment",
        "stage": "execution",
        "message": expected["message"],
        "guidance": expected["guidance"],
        "lesson": expected["lesson"],
        "last_durable": expected["last_durable"]["commit"],
        "errors": [],
    }
    assert new_commits(project) == 0
    assert edit_draft(studio.http, form_of(card, change="Match 1024 in both stages")).status_code == 200
    edited = open_card(studio.http)
    assert edited is not None and edited["refusal"] is None
    fake_clo.script()
    assert submit(studio.http).status_code == 202
    wait_for_state(studio.http, None)
    requests = [call["request"] for call in fake_clo.calls("clo", "change")]
    assert [r["instruction"] for r in requests if isinstance(r, dict)] == ["Make it red", "Match 1024 in both stages"]
    assert new_commits(project) == 1


def test_a_request_optimus_finds_invalid_or_a_file_with_no_input_is_refused_before_anything_is_sent(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    ((spare, _),) = uploaded(studio, project, "spare.png")
    draft(studio, agent, files=[{"attachment_id": spare, "input": None}])

    unassigned = submit(studio.http)

    assert (unassigned.status_code, unassigned.json()["error"]["kind"]) == (422, "draft_invalid")
    assert "spare.png" in unassigned.json()["error"]["message"]
    assert fake_clo.calls("clo", "change") == []
    card = open_card(studio.http)
    assert card is not None
    assert edit_draft(studio.http, form_of(card, files=[])).status_code == 200
    correction = "Say what to change in a sentence or two."
    errors = [{"path": "instruction", "code": "FIELD_VALUE", "correction": correction}]
    fake_clo.script(validate={"valid": False, "errors": errors, "effective": {"sample_count": 2}})

    invalid = submit(studio.http)

    assert (invalid.status_code, invalid.json()["error"]["kind"]) == (422, "draft_invalid")
    assert correction in invalid.json()["error"]["message"]
    assert fake_clo.calls("clo", "change") == []
    draft_again = open_card(studio.http)
    assert draft_again is not None and draft_again["state"] == "draft" and draft_again["refusal"] is None
    assert edit_draft(studio.http, form_of(draft_again, change="Say it plainly")).status_code == 200


def test_stop_interrupts_the_change_and_the_card_is_a_draft_again_with_optimuss_interruption(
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
    assert card["state"] == "draft"
    assert (card["refusal"]["code"], card["refusal"]["category"]) == ("INTERRUPTED", "interruption")
    assert card["refusal"]["guidance"] == "Send the change again."
    assert new_commits(project) == 0
    assert edit_draft(studio.http, form_of(card, context="Keep the sky")).status_code == 200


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
    assert new_commits(project) == 1 and len(fake_clo.calls("clo", "change")) == 1


def test_a_reopened_studio_after_a_crash_shows_the_draft_again_and_says_no_answer_came_back(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    first, agent, project = started(start_server, tmp_path)
    draft(first, agent)
    fake_clo.script(change=[{"do": "hold"}])
    submit(first.http).raise_for_status()
    fake_clo.wait_until_holding()
    stored = json.loads(next((project / ".git/trellis-studio/threads").glob("*/card.json")).read_text())
    os.killpg(stored["pid"], signal.SIGKILL)
    first.stop()

    second = start_server(project, FakeAgent())

    card = open_card(second.http)
    assert card is not None and card["state"] == "draft" and card["change"] == "Make it red"
    assert card["refusal"]["code"] == "no_answer"
    fake_clo.script()
    submit(second.http).raise_for_status()
    wait_for_state(second.http, None)
    assert new_commits(project) == 1


def test_approve_and_go_is_refused_while_a_reply_runs_and_works_once_it_ends(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    draft(studio, agent)
    send(studio.http, "Tighten it")
    reply = agent.reply(2)
    assert (open_card(studio.http) or {}).get("replying") is True

    during = submit(studio.http)

    assert (during.status_code, during.json()["error"]["kind"]) == (409, "reply_running")
    assert fake_clo.calls("clo", "validate") == [] and fake_clo.calls("clo", "change") == []
    still = open_card(studio.http)
    assert still is not None and still["state"] == "draft" and still["started_at"] is None
    reply.complete()
    wait_until(lambda: entries(studio.http)[-1]["state"] == "completed", "the reply to finish")
    fake_clo.script(change=[{"do": "commit"}])
    after = submit(studio.http)
    assert after.status_code == 202


# Every form field the operator can set, as a path into the saved form, that Approve & Go carries in the request.
# `web/src/ChangeDraft.test.tsx` holds the same list and fails when a control the form shows saves any other field, so
# a visible control whose value the request lacks fails there or here.
SENT_FORM_FIELDS = (
    "change",
    "context",
    "sample_count",
    "rows[].kind_id",
    "rows[].text",
    "rows[].every_image",
    "files[].input",
)


def test_every_form_field_the_operator_can_set_reaches_the_request_and_a_rows_stored_value_does_not(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    ((reference, reference_path),) = uploaded(studio, project, "lighthouse.png")
    card = draft(studio, agent, files=[{"attachment_id": reference, "input": None}])
    rows = form_of(card)["rows"]
    assert isinstance(rows, list)
    rows[0] = {**rows[0], "kind_id": "warning_count", "text": "MARK-ROW-0", "value": 424242}
    rows[1] = {**rows[1], "text": "MARK-ROW-1"}
    rows[4] = {**rows[4], "every_image": True, "text": "MARK-ROW-4"}
    form = form_of(
        card,
        change="MARK-CHANGE",
        context="MARK-CONTEXT",
        sample_count=7,
        rows=rows,
        files=[{"attachment": reference, "name": "lighthouse.png", "dest": None, "input": "reference_image"}],
    )
    assert edit_draft(studio.http, form).status_code == 200
    fake_clo.script(change=[{"do": "hold"}, {"do": "commit"}])

    assert submit(studio.http).status_code == 202
    fake_clo.wait_until_holding()

    (call,) = fake_clo.calls("clo", "change")
    request = call["request"]
    assert isinstance(request, dict)
    assert (request["instruction"], request["context"], request["sample_count"]) == ("MARK-CHANGE", "MARK-CONTEXT", 7)
    assert request["inputs"] == {"reference_image": [reference_path]}
    edits = json.dumps(request["rubric_edits"])
    for marker in ("MARK-ROW-0", "MARK-ROW-1", "MARK-ROW-4", "warning_count", "s-cottage-visible-every-image"):
        assert marker in edits, f"{marker} is a form field the request does not carry"
    assert "424242" not in json.dumps(request), "a row's stored value is not part of the request"
    stored = open_card(studio.http)
    assert stored is not None and stored["rows"][0]["value"] == 424242
    fake_clo.release()
    wait_for_state(studio.http, None)
