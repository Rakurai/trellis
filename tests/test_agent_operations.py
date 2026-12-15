"""What the Studio Agent can read and write: its three operations, observed through real routes and real Git.

The fake at the agent boundary calls each operation as a tool call would; everything behind it is the studio's own.
"""

import json
import logging
from pathlib import Path

import pytest

from agent_support import (
    Session,
    StartServer,
    complete_draft,
    draft_input,
    identifier,
    refs,
    start_session,
    stored_workflow,
    workflow_document,
)
from conftest import git
from proposal_support import (
    PROPOSAL_REF,
    VERSIONS,
    FakeNodeTypes,
    complete_body,
    save_body,
    saved,
    version_ids,
    workflow_text,
)
from thread_support import PNG, attach, entries, repository_state
from trellis_studio.agent.operations import OPERATION_NAMES

AGENT_IDENTITY = "Trellis Studio Agent <studio-agent@localhost>"
INCOMPLETE = {
    ("slot_unbound", "Structure"),
    ("seeds_missing", "seeds"),
    ("output_count_invalid", "output count"),
    ("no_required_check", "evaluation"),
}


def problem_pairs(readiness: object) -> set[tuple[str, str]]:
    assert isinstance(readiness, dict) and readiness["kind"] == "incomplete"
    return {(problem["code"], problem["subject"]) for problem in readiness["problems"]}


def view(session: Session, version_id: str) -> dict[str, object]:
    response = session.http.get(f"{VERSIONS}/{version_id}")
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def test_the_agent_lists_references_by_identity_purpose_and_metadata_and_never_their_pixels(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    attached = attach(session.http, "structure").json()

    result = session.reply.call("list_references")

    assert result.refused is False
    assert result.content == {
        "references": [
            {
                "id": attached["id"],
                "purpose": "structure",
                "filename": "pose.png",
                "media_type": "image/png",
                "size_bytes": len(PNG),
            }
        ]
    }
    assert PNG[8:].decode() not in json.dumps(result.content)


def test_a_draft_is_a_full_save_in_the_version_store_attributed_to_the_agent(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, "structure").json()["id"]
    first = saved(session.http, save_body(workflow_text()))

    result = session.reply.call("draft_run_config", complete_draft(reference, based_on=identifier(first)))

    assert result.refused is False
    assert result.content["kind"] == "saved" and result.content["created"] is True
    drafted = str(result.content["version_id"])
    assert result.content["readiness"] == {"kind": "ready"}
    assert version_ids(session.http) == [drafted, identifier(first)]
    assert git(session.project, "rev-parse", PROPOSAL_REF) == drafted
    assert git(session.project, "log", "-1", "--format=%an <%ae>", drafted) == AGENT_IDENTITY
    assert git(session.project, "log", "-1", "--format=%an <%ae>", identifier(first)) == "Trellis <trellis@localhost>"
    shown = view(session, drafted)
    assert shown["source"] == "agent" and shown["readiness"] == {"kind": "ready"}
    config = shown["run_config"]
    assert isinstance(config, dict)
    assert config["bindings"] == [{"reference_id": reference, "purpose": "structure", "slot": "Structure"}]
    assert config["intended_change"] == {"kind": "baseline_only"}
    assert config["budget"] == {"seeds": [11, 12], "output_count": 2}
    assert [check["id"] for check in config["evaluation"]["checks"]] == ["prompt-adherence", "style-median"]
    assert stored_workflow(session.project, drafted)["nodes"] == workflow_document()["nodes"]


def test_each_version_says_whether_it_came_from_the_agent_or_from_an_edit(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    first = saved(session.http, save_body(workflow_text()))
    revision = draft_input(based_on=identifier(first), seeds=[5])
    drafted = str(session.reply.call("draft_run_config", revision).content["version_id"])
    edited = saved(session.http, save_body(None, seeds=[3]))

    listed = session.http.get(VERSIONS).json()["versions"]

    assert [(entry["id"], entry["source"]) for entry in listed] == [
        (identifier(edited), "operator"),
        (drafted, "agent"),
        (identifier(first), "operator"),
    ]
    assert first["source"] == edited["source"] == "operator"


def test_an_incomplete_draft_is_saved_and_every_missing_piece_is_named(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    result = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()))

    assert result.refused is False and result.content["kind"] == "saved"
    assert problem_pairs(result.content["readiness"]) == INCOMPLETE
    drafted = str(result.content["version_id"])
    assert problem_pairs(view(session, drafted)["readiness"]) == INCOMPLETE
    assert session.http.get(VERSIONS).json()["versions"][0]["readiness"]["kind"] == "incomplete"


def test_a_complete_draft_is_still_not_ready_while_the_installed_node_types_are_unavailable(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, None)
    reference = attach(session.http, "structure").json()["id"]

    result = session.reply.call("draft_run_config", complete_draft(reference))

    assert result.content["kind"] == "saved"
    assert problem_pairs(result.content["readiness"]) == {("node_types_unavailable", "node types")}
    assert problem_pairs(view(session, str(result.content["version_id"]))["readiness"]) == {
        ("node_types_unavailable", "node types")
    }


def test_a_draft_that_changes_nothing_creates_no_version(start_server: StartServer, tmp_path: Path) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, "structure").json()["id"]
    operator = saved(session.http, complete_body(reference, workflow=json.dumps(workflow_document(), indent=1)))

    same_workflow = session.reply.call("draft_run_config", complete_draft(reference, based_on=identifier(operator)))
    kept_workflow = session.reply.call(
        "draft_run_config", complete_draft(reference, based_on=identifier(operator)) | {"workflow": None}
    )

    for result in (same_workflow, kept_workflow):
        assert result.refused is False
        assert result.content["kind"] == "saved" and result.content["created"] is False
        assert result.content["version_id"] == identifier(operator)
    assert version_ids(session.http) == [identifier(operator)]
    assert view(session, identifier(operator))["source"] == "operator"


def test_stale_link_counters_are_normalized_before_the_workflow_is_checked_and_stored(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    document = workflow_document(last_link_id=1, last_node_id=2)
    document["links"] = [[3, 4, 0, 8, 0, "IMAGE"]]
    document["nodes"][0]["outputs"][0]["links"] = [3]  # type: ignore[index]
    document["nodes"][1]["inputs"][0]["link"] = 3  # type: ignore[index]

    result = session.reply.call("draft_run_config", draft_input(workflow=document))

    assert result.refused is False and result.content["kind"] == "saved"
    stored = stored_workflow(session.project, str(result.content["version_id"]))
    assert (stored["last_link_id"], stored["last_node_id"]) == (3, 8)
    assert (stored["nodes"], stored["links"]) == (document["nodes"], document["links"])


def test_a_workflow_given_as_json_text_is_checked_like_one_given_as_an_object(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    result = session.reply.call("draft_run_config", draft_input(workflow=json.dumps(workflow_document())))

    assert result.refused is False and result.content["kind"] == "saved"
    assert stored_workflow(session.project, str(result.content["version_id"]))["nodes"] == workflow_document()["nodes"]


@pytest.mark.parametrize(
    ("workflow", "explains"),
    [
        ("this is not json", "UI"),
        ({"3": {"class_type": "KSampler", "inputs": {}}}, "API format"),
        ({"nodes": []}, "UI"),
        (["nodes"], "UI"),
    ],
)
def test_a_workflow_that_is_not_ui_format_is_refused_with_an_explanation_and_creates_no_version(
    start_server: StartServer, tmp_path: Path, workflow: object, explains: str
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    before = (repository_state(session.project), refs(session.project))

    result = session.reply.call("draft_run_config", draft_input(workflow=workflow))

    assert result.refused is True
    assert result.content["kind"] == "refused" and result.content["reason"] == "workflow_invalid"
    assert explains in str(result.content["message"])
    assert version_ids(session.http) == []
    assert (repository_state(session.project), refs(session.project)) == before


@pytest.mark.parametrize(
    "damage",
    [
        {"checks": [{"id": "c1", "label": "x", "kind": "CANARY-KIND-31", "scope": "per_output"}]},
        {"output_count": "CANARY-COUNT-31"},
        {"seeds": ["CANARY-SEED-31"]},
        {"checks": [{"id": "c1", "label": "x", "kind": "required", "scope": "per_output", "weight": 0.5}]},
        {"surprise": "CANARY-FIELD-31"},
    ],
)
def test_malformed_draft_input_is_refused_at_the_boundary_and_its_values_are_never_echoed(
    start_server: StartServer, tmp_path: Path, damage: dict[str, object]
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    result = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()) | damage)

    assert result.refused is True and result.content["reason"] == "invalid_input"
    assert str(result.content["message"]).strip()
    assert "CANARY" not in json.dumps(result.content)
    assert "CANARY" not in json.dumps(entries(session.http))
    assert version_ids(session.http) == []


@pytest.mark.parametrize("arguments", [None, "a string", ["a list"], 7])
def test_draft_arguments_that_are_not_an_object_are_refused(
    start_server: StartServer, tmp_path: Path, arguments: object
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    result = session.reply.call("draft_run_config", arguments)

    assert result.refused is True and result.content["reason"] == "invalid_input"
    assert version_ids(session.http) == []


def test_a_draft_binding_an_unknown_reference_or_one_slot_twice_is_refused(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, "structure").json()["id"]

    unknown = session.reply.call(
        "draft_run_config", draft_input(workflow=workflow_document(), bindings=[("f" * 32, "Structure")])
    )
    twice = session.reply.call(
        "draft_run_config",
        draft_input(workflow=workflow_document(), bindings=[(reference, "Structure"), (reference, "Structure")]),
    )

    for result in (unknown, twice):
        assert result.refused is True and result.content["reason"] == "proposal_invalid"
        assert str(result.content["message"]).strip()
    assert version_ids(session.http) == []


def test_a_draft_must_revise_the_newest_version_and_a_stale_one_is_refused_without_a_version(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    first = saved(session.http, save_body(workflow_text()))

    blind = session.reply.call("draft_run_config", draft_input())
    revised = session.reply.call("draft_run_config", draft_input(based_on=identifier(first), seeds=[1]))
    newer = saved(session.http, save_body(None, seeds=[2]))
    stale = session.reply.call("draft_run_config", draft_input(based_on=str(revised.content["version_id"]), seeds=[9]))

    assert blind.refused is True and blind.content["reason"] == "proposal_changed"
    assert revised.refused is False and revised.content["created"] is True
    assert stale.refused is True and stale.content["reason"] == "proposal_changed"
    assert identifier(newer)[:7] in str(stale.content["message"])
    assert version_ids(session.http)[0] == identifier(newer)
    assert len(version_ids(session.http)) == 3


def test_a_first_draft_without_a_workflow_is_refused(start_server: StartServer, tmp_path: Path) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    result = session.reply.call("draft_run_config", draft_input())

    assert result.refused is True and result.content["reason"] == "proposal_invalid"
    assert version_ids(session.http) == []


def test_reading_a_version_gives_its_run_config_and_a_workflow_summary_without_text_or_paths(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    document = workflow_document()
    document["nodes"].append(  # type: ignore[attr-defined]
        {
            "id": 9,
            "type": "KSampler",
            "title": "CANARY-TITLE-ALLOWED",
            "inputs": [],
            "outputs": [],
            "widgets_values": ["CANARY-PROMPT-52", 20, True, 0.5, "/home/me/models/CANARY-PATH-52.safetensors"],
        }
    )
    first = saved(session.http, save_body(json.dumps(document), seeds=[4], output_count=1))

    result = session.reply.call("read_proposal_version", {"version_id": None})

    assert result.refused is False and result.content["kind"] == "version"
    assert result.content["id"] == identifier(first) and result.content["source"] == "operator"
    assert result.content["readiness"] == first["readiness"]
    assert result.content["run_config"] == first["run_config"]
    summary = result.content["workflow"]
    assert isinstance(summary, dict)
    assert summary["image_slots"] == ["Structure"]
    nodes = {node["id"]: node for node in summary["nodes"]}
    assert nodes["4"] == {
        "id": "4",
        "type": "LoadImage",
        "title": "Structure",
        "widget_values": [],
        "text_values_withheld": 0,
    }
    assert nodes["9"]["widget_values"] == [20, True, 0.5]
    assert nodes["9"]["text_values_withheld"] == 2
    assert summary["links"] == [{"from_node": "4", "to_node": "8", "type": "IMAGE"}]
    assert "CANARY-PROMPT-52" not in json.dumps(result.content)
    assert "CANARY-PATH-52" not in json.dumps(result.content)


def test_the_agent_reads_a_chosen_earlier_version_and_is_told_when_there_is_none_or_it_is_not_found(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())

    empty = session.reply.call("read_proposal_version", {"version_id": None})
    first = saved(session.http, save_body(workflow_text(), seeds=[1]))
    saved(session.http, save_body(None, seeds=[2]))
    earlier = session.reply.call("read_proposal_version", {"version_id": identifier(first)})
    unknown = session.reply.call("read_proposal_version", {"version_id": "e" * 40})
    malformed = session.reply.call("read_proposal_version", {"version_id": 5})

    assert empty.refused is False and empty.content == {"kind": "none"}
    assert earlier.content["id"] == identifier(first)
    assert earlier.content["run_config"]["budget"]["seeds"] == [1]  # type: ignore[index]
    assert unknown.refused is True and unknown.content["reason"] == "not_found"
    assert malformed.refused is True and malformed.content["reason"] == "invalid_input"


def test_no_operation_the_agent_can_call_changes_main_the_working_tree_or_any_ref_but_the_proposal_for_a_draft(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, "structure").json()["id"]
    first = saved(session.http, save_body(workflow_text()))
    calls: dict[str, tuple[object | None, bool]] = {
        "list_references": (None, False),
        "read_proposal_version": ({"version_id": identifier(first)}, False),
        "draft_run_config": (complete_draft(reference, based_on=identifier(first)), True),
    }
    assert set(calls) == set(OPERATION_NAMES)
    unchanged = repository_state(session.project)
    refs_before = refs(session.project)

    for name, (arguments, writes) in calls.items():
        before = refs(session.project)
        result = session.reply.call(name, arguments)

        assert result.refused is False, name
        after = refs(session.project)
        assert {ref for ref in after if after[ref] != before.get(ref)} == ({PROPOSAL_REF} if writes else set()), name
        assert repository_state(session.project) == unchanged, name

    final = refs(session.project)
    assert {ref for ref in final if final[ref] != refs_before.get(ref)} == {PROPOSAL_REF}


def test_operations_refuse_once_their_reply_has_ended_and_change_nothing(
    start_server: StartServer, tmp_path: Path
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    with session.studio.events() as stream:
        session.reply.complete()
        stream.wait_for_revision(3)

    result = session.reply.call("draft_run_config", draft_input(workflow=workflow_document()))

    assert result.refused is True and result.content["reason"] == "unavailable"
    assert version_ids(session.http) == []
    assert [entry["state"] for entry in entries(session.http) if entry["kind"] == "agent"] == ["completed"]


def test_nothing_the_agent_sends_or_reads_is_logged_beyond_operation_names_and_counts(
    start_server: StartServer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, "structure").json()["id"]
    document = workflow_document()
    document["nodes"][0]["widgets_values"] = ["CANARY-WIDGET-77"]  # type: ignore[index]
    draft = complete_draft(reference, workflow=document)
    draft["constraints"] = ["CANARY-CONSTRAINT-77"]
    draft["checks"][0]["label"] = "CANARY-LABEL-77"  # type: ignore[index]

    session.reply.call("list_references")
    saved_draft = session.reply.call("draft_run_config", draft)
    session.reply.call("read_proposal_version", {"version_id": None})
    malformed = draft_input(based_on=str(saved_draft.content["version_id"])) | {"seeds": "CANARY-BAD-77"}
    session.reply.call("draft_run_config", malformed)

    assert saved_draft.refused is False
    assert "CANARY" not in caplog.text
    assert "CANARY" not in json.dumps(entries(session.http))
    for name in OPERATION_NAMES:
        assert any(name in record.getMessage() for record in caplog.records), name
