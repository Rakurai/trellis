"""The editable change draft through the real routes with the fake `clo`: what the agent writes, what the operator
edits, when the form is read-only, and what survives a restart. Approve & Go is in `test_approve_and_go.py`.

Row kinds and the rubric come from Optimus's fixtures (`tests/fixtures/plugin/row-kinds.json`, `caller/rubric.json`);
the expected ids below are spelled out here so a Trellis-side copy of either would not satisfy them."""

import json
from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, card_arguments, draft_arguments, edit_draft, open_card, row_ids
from clo_support import FakeClo, wait_until
from conftest import git, make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import entries, send

StartServer = Callable[..., Studio]

FIXTURE_ROWS = [
    ("q-duration", "execution_duration"),
    ("q-warning-count", "warning_count"),
    ("q-subject-present", "subject_present"),
    ("q-dominant-style", "dominant_style"),
    ("q-cottage-visible", "subject_present"),
]


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, FakeAgent, Path]:
    agent = FakeAgent()
    project = make_project(tmp_path / "project")
    return start_server(project, agent), agent, project


def test_the_agents_draft_holds_instruction_context_count_files_and_the_branch_rubric_as_rows_with_no_goal(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)

    agent_writes(
        studio, agent, draft_arguments(change="Make it red", context="The reference shows a lighthouse", sample_count=3)
    )

    card = open_card(studio.http)
    assert card is not None and card["state"] == "draft" and card["kind"] == "change"
    assert (card["change"], card["context"], card["sample_count"], card["files"]) == (
        "Make it red",
        "The reference shows a lighthouse",
        3,
        [],
    )
    assert card.get("goal") is None
    assert row_ids(card) == FIXTURE_ROWS
    assert card["rows"][3]["text"] == "What is the dominant visual style?"
    assert fake_clo.calls("clo", "optimize") == []


def test_a_change_draft_that_names_a_goal_is_refused_in_words(start_server: StartServer, tmp_path: Path) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    send(studio.http, "Please prepare this")
    reply = agent.reply()

    named = {"axes": [{"name": "red", "description": "The image looks red", "weight": 1}]}

    written = reply.call("write_card", card_arguments(goal=named))

    assert written.refused and "goal" in str(written.content["message"])
    assert open_card(studio.http) is None


def test_the_row_kinds_the_form_offers_are_the_ones_clo_schema_prints_and_a_refusal_keeps_optimuss_words(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, _, _ = started(start_server, tmp_path)

    offered = studio.http.get("/api/project/row-kinds")

    assert offered.status_code == 200
    assert [kind["kind_id"] for kind in offered.json()["row_kinds"]] == [
        "execution_duration",
        "warning_count",
        "subject_present",
        "dominant_style",
    ]
    sharpness = {"kind_id": "sharpness", "label": "Sharpness", "answer_type": "float", "source": "vlm"}
    fake_clo.script(schema={"row-kinds": {"row_kinds": [sharpness], "measurements": []}})
    assert studio.http.get("/api/project/row-kinds").json() == {"row_kinds": [sharpness], "measurements": []}
    fake_clo.script(schema={"row-kinds": {"fail": {"code": "NOT_A_PROJECT", "message": "No plugin is active."}}})
    refused = studio.http.get("/api/project/row-kinds")
    assert refused.status_code >= 400 and "No plugin is active." in refused.json()["error"]["message"]


def test_the_form_is_read_only_exactly_while_a_reply_runs_and_the_operators_edits_then_stand(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    agent_writes(studio, agent, draft_arguments())
    draft = open_card(studio.http)
    assert draft is not None and draft["replying"] is False
    send(studio.http, "Tighten it")
    reply = agent.reply(2)
    edit: dict[str, object] = {
        "change": "Make it blue",
        "context": "Keep the sky",
        "sample_count": 4,
        "files": [],
        "rows": [
            {"question_id": "q-duration", "kind_id": "execution_duration", "text": "How long did it take?", "value": 3},
            {"question_id": None, "kind_id": "dominant_style", "text": "Which style?", "value": "illustrated"},
        ],
    }

    during = edit_draft(studio.http, edit)
    running = open_card(studio.http)
    reply.complete()
    wait_until(lambda: entries(studio.http)[-1]["state"] == "completed", "the reply to finish")
    after = edit_draft(studio.http, edit)

    assert during.status_code == 409 and during.json()["error"]["kind"] == "reply_running"
    assert running is not None and running["replying"] is True and running["change"] == "Make it red"
    assert after.status_code == 200
    card = open_card(studio.http)
    assert card is not None and card["replying"] is False
    assert (card["change"], card["context"], card["sample_count"]) == ("Make it blue", "Keep the sky", 4)
    assert [(row["kind_id"], row["text"], row["value"]) for row in card["rows"]] == [
        ("execution_duration", "How long did it take?", 3),
        ("dominant_style", "Which style?", "illustrated"),
    ]
    assert card["rows"][0]["question_id"] == "q-duration" and card["rows"][1]["question_id"]


def test_the_draft_is_kept_outside_git_survives_a_restart_and_a_rewrite_that_names_no_rows_keeps_the_operators(
    start_server: StartServer, tmp_path: Path
) -> None:
    first, agent, project = started(start_server, tmp_path)
    agent_writes(first, agent, draft_arguments())
    edit: dict[str, object] = {
        "change": "Make it blue",
        "context": "Keep the sky",
        "sample_count": 4,
        "files": [],
        "rows": [{"question_id": "q-duration", "kind_id": "execution_duration", "text": "How long?", "value": None}],
    }
    assert edit_draft(first.http, edit).status_code == 200
    first.stop()

    reopened = FakeAgent()
    second = start_server(project, reopened)

    card = open_card(second.http)
    assert card is not None
    assert (card["change"], card["context"], card["sample_count"]) == ("Make it blue", "Keep the sky", 4)
    assert row_ids(card) == [("q-duration", "execution_duration")]
    assert git(project, "status", "--porcelain") == ""
    (stored,) = (project / ".trellis/threads").glob("*/card.json")
    assert json.loads(stored.read_text())["context"] == "Keep the sky"
    agent_writes(second, reopened, draft_arguments(change="Make it green"))
    rewritten = open_card(second.http)
    assert rewritten is not None and rewritten["change"] == "Make it green"
    assert row_ids(rewritten) == [("q-duration", "execution_duration")]


def test_the_agent_reads_the_context_the_operator_added(start_server: StartServer, tmp_path: Path) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    agent_writes(studio, agent, draft_arguments())
    edit: dict[str, object] = {
        "change": "Make it red",
        "context": "From the operator",
        "sample_count": None,
        "files": [],
        "rows": [],
    }
    assert edit_draft(studio.http, edit).status_code == 200
    send(studio.http, "What context is there?")
    reply = agent.reply(2)

    read = reply.call("read_card", {"id": None})

    card = read.content["card"]
    assert isinstance(card, dict) and card["context"] == "From the operator"


def test_the_inputs_the_form_offers_are_the_ones_clo_schema_plugin_declares_and_a_refusal_keeps_optimuss_words(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, _, _ = started(start_server, tmp_path)

    offered = studio.http.get("/api/project/plugin-inputs")

    assert offered.status_code == 200
    assert [(i["name"], i["kind"], i["required"]) for i in offered.json()["inputs"]] == [
        ("reference_image", "file", False),
        ("pose_images", "directory", False),
    ]
    fake_clo.script(schema={"plugin": {"inputs": []}})
    assert studio.http.get("/api/project/plugin-inputs").json() == {"inputs": []}
    fake_clo.script(schema={"plugin": {"fail": {"code": "NOT_A_PROJECT", "message": "No plugin is active."}}})
    refused = studio.http.get("/api/project/plugin-inputs")
    assert refused.status_code >= 400 and "No plugin is active." in refused.json()["error"]["message"]


def test_a_branch_without_a_rubric_file_starts_a_draft_with_no_rows(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio, agent, project = started(start_server, tmp_path)
    git(project, "branch", "red", "main")
    fake_clo.script(show={"red": {"rubric": {"questions": [], "summaries": []}}})

    agent_writes(studio, agent, draft_arguments(), branch="red")

    card = open_card(studio.http, "red")
    assert card is not None and card["rows"] == []


def test_a_change_drafts_rows_take_no_value_from_the_agent_which_is_refused_in_words_and_the_rows_it_writes_hold_none(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    send(studio.http, "Please prepare this")
    reply = agent.reply()
    row = {"question_id": "q-duration", "kind_id": "execution_duration", "text": "How long did it take?"}

    refused = reply.call("write_card", draft_arguments(rows=[{**row, "value": 3}]))
    accepted = reply.call("write_card", draft_arguments(rows=[row]))

    assert refused.refused and "value" in str(refused.content["message"])
    assert not accepted.refused
    card = open_card(studio.http)
    assert card is not None
    assert [(each["question_id"], each["value"]) for each in card["rows"]] == [("q-duration", None)]


def test_the_rows_the_agent_reads_carry_no_value_so_they_can_be_written_back_as_read(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    send(studio.http, "Please prepare this")
    reply = agent.reply()
    reply.call("write_card", draft_arguments(rows=None))

    read = reply.call("read_card", {"id": None})
    rows = read.content["card"]["rows"]  # type: ignore[index]
    written_back = reply.call("write_card", draft_arguments(rows=rows))

    assert [row["question_id"] for row in rows] == [question for question, _ in FIXTURE_ROWS]
    assert all("value" not in row for row in rows)
    assert not written_back.refused


def test_the_rows_in_a_write_result_carry_no_value_so_they_can_be_written_back(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio, agent, _ = started(start_server, tmp_path)
    send(studio.http, "Please prepare this")
    reply = agent.reply()

    written = reply.call("write_card", draft_arguments(rows=None))
    rows = written.content["card"]["rows"]  # type: ignore[index]
    written_back = reply.call("write_card", draft_arguments(rows=rows))

    assert rows and all("value" not in row for row in rows)
    assert not written_back.refused
