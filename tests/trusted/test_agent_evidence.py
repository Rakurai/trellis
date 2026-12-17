"""The agent reads recorded evidence only through projections with no operator- or engine-authored text (slice #210,
R1 to R7), through real routes and real Git, with the engine a substitute process, the Studio Agent runtime a fake and
the credential store in memory. No real agent call. The operations' wire contract is in `evidence_support`.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

import pytest

from agent_support import complete_draft, start_session
from attempt_support import await_complete, fail_attempt, started_attempt
from baseline_support import (
    REFERENCE,
    SLOT,
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
)
from evidence_support import (
    FILENAME,
    PLANTED,
    PURPOSE,
    RAW_RECORD,
    WORKFLOW,
    config_planting,
    judged_attempt,
    plant_reference,
    plant_result,
    retitled_fork,
    revisions_of,
)
from fake_agent import FakeAgent, FakeReply
from fork_support import fork_directory, parent_send, state_dir
from main_support import plumb_revision
from proposal_support import VERSIONS, FakeNodeTypes
from substitute_engine import DIAGNOSTIC
from thread_support import THREAD, attach
from trellis_studio.agent.evidence import DamagedForkRecord, EvidenceReader, ReadyForkRecord
from trellis_studio.agent.operations import OPERATION_NAMES
from trellis_studio.agent.prompt import render
from trusted_support import CANARY, HANDLE, register

SECOND = "cd" * 16


def reply_in(studio: Any, agent: FakeAgent) -> FakeReply:
    assert parent_send(studio, "Look around").status_code == 202
    return agent.reply(1)


def refusal(content: dict[str, object]) -> tuple[object, object]:
    assert content["kind"] == "refused"
    return content["reason"], content["message"]


def assert_in_words(message: object) -> None:
    assert isinstance(message, str) and message.endswith(".") and " " in message


def test_the_agent_lists_references_by_identifier_media_type_and_role_in_the_order_they_were_attached(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """Both references are stored as they were before roles existed, so each lists as unassigned (slice #223, R3)."""
    baseline.add_reference(SECOND)
    plant_reference(baseline.path)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        listing = reply_in(studio, agent).call("list_references")

    assert listing.refused is False
    assert listing.content == {
        "references": [
            {"id": REFERENCE, "media_type": "image/png", "role": "unassigned"},
            {"id": SECOND, "media_type": "image/png", "role": "unassigned"},
        ]
    }
    assert PURPOSE not in json.dumps(listing.content) and FILENAME not in json.dumps(listing.content)


def test_reading_a_version_names_each_binding_by_reference_and_slot_and_never_its_purpose(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    plant_reference(baseline.path)
    baseline.commit(config_planting())
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        version = reply_in(studio, agent).call("read_proposal_version", {"version_id": None})

    assert version.refused is False
    run_config = version.content["run_config"]
    assert isinstance(run_config, dict)
    assert run_config["bindings"] == [{"reference_id": REFERENCE, "slot": SLOT}]
    assert PURPOSE not in json.dumps(version.content)


def test_the_agent_can_still_draft_a_binding_from_identifiers_and_the_stored_version_keeps_the_operators_purpose(
    start_server: Any, tmp_path: Any
) -> None:
    session = start_session(start_server, tmp_path, FakeNodeTypes())
    reference = attach(session.http, PURPOSE).json()["id"]

    drafted = session.reply.call("draft_run_config", complete_draft(reference))

    assert drafted.refused is False and drafted.content["readiness"] == {"kind": "ready"}
    shown = session.http.get(f"{VERSIONS}/{drafted.content['version_id']}").json()
    assert shown["run_config"]["bindings"] == [{"reference_id": reference, "purpose": PURPOSE, "slot": "Structure"}]


def test_the_prompt_names_every_operation_and_no_longer_promises_text_the_agent_cannot_read() -> None:
    instructions = render()

    for name in OPERATION_NAMES:
        assert name in instructions, name
    assert "their purpose, filename and size" not in instructions
    assert "ids and purposes" not in instructions


def test_a_result_is_read_as_state_scores_verdicts_and_slot_statuses_and_nothing_the_engine_wrote(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Any
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine)
        plant_result(baseline, attempt_id)

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False
    assert result.content == {
        "kind": "result",
        "attempt_id": attempt_id,
        "state": "complete",
        "run_config_version": version,
        "explanation": None,
        "result": {
            "evidence": "unrecorded",
            "qualifies": True,
            "outputs": [{"slot_id": "output-1", "index": 1, "status": "scored"}],
            "verdicts": [{"check_id": "aesthetic-floor", "slot_id": "output-1", "verdict": "passed", "score": 0.8125}],
        },
    }
    shown = json.dumps(result.content)
    for marker in (PLANTED["score axis"], PLANTED["detection element"], PLANTED["detection evidence"]):
        assert marker not in shown, marker
    assert str(tmp_path) not in shown and str(tmp_path.resolve()) not in shown


def test_a_failed_run_is_read_as_its_closed_explanation_and_missing_slots_with_no_engine_message_or_path(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Any
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        attempt_id = fail_attempt(studio, engine, baseline.commit())

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False
    assert result.content["state"] == "complete" and result.content["explanation"] == "comfyui_unreachable"
    assert result.content["result"] == {
        "evidence": "unrecorded",
        "qualifies": False,
        "outputs": [{"slot_id": "output-1", "index": 1, "status": "missing"}],
        "verdicts": [{"check_id": "aesthetic-floor", "slot_id": "output-1", "verdict": "unverified", "score": None}],
    }
    shown = json.dumps(result.content)
    assert DIAGNOSTIC not in shown and "ENGINE-FREE-TEXT" not in shown
    assert str(tmp_path) not in shown and str(tmp_path.resolve()) not in shown


def test_an_attempt_still_running_has_a_state_and_no_result_and_a_placeholder_scorer_is_named_as_one(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version = baseline.commit()
        attempt_id, _, _ = started_attempt(studio, engine, version)

        running = reply.call("read_result", {"attempt_id": attempt_id})
        engine.release_render()
        await_complete(studio, attempt_id)
        placeholder = reply.call("read_result", {"attempt_id": attempt_id})

    assert running.refused is False
    assert running.content["state"] == "running" and running.content["result"] is None
    assert placeholder.content["state"] == "complete"
    result = placeholder.content["result"]
    assert isinstance(result, dict)
    assert result["evidence"] == "placeholder" and result["qualifies"] is False
    assert [row["verdict"] for row in result["verdicts"]] == ["unverified"]  # a stub's scores are not a judgment


@pytest.mark.parametrize(
    "arguments, reason",
    [
        pytest.param({"attempt_id": "f" * 32}, "not_found", id="an attempt that was never recorded"),
        pytest.param({"attempt_id": "../../etc/PLANT-passwd"}, "not_found", id="an id that cannot name an attempt"),
        pytest.param({"attempt_id": 7}, "invalid_input", id="an id of the wrong type"),
        pytest.param({}, "invalid_input", id="no id"),
    ],
)
def test_an_unknown_attempt_or_bad_arguments_are_refused_in_words_that_echo_nothing_the_agent_sent(
    baseline: BaselineProject, engine: SubstituteEngine, arguments: dict[str, object], reason: str
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        result = reply_in(studio, agent).call("read_result", arguments)

    assert result.refused is True
    found_reason, message = refusal(result.content)
    assert found_reason == reason
    assert_in_words(message)
    assert "PLANT" not in json.dumps(result.content) and "f" * 32 not in json.dumps(result.content)


def test_main_reads_as_no_revisions_until_it_has_one_and_then_lists_them_oldest_first_by_identifier(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        empty = reply.call("list_main_revisions")
        version, attempt_id = judged_attempt(studio, baseline, engine)
        revisions_of(baseline, version, attempt_id)

        listed = reply.call("list_main_revisions")

    assert empty.refused is False and empty.content == {"revisions": []}
    assert listed.refused is False
    assert listed.content == {
        "revisions": [
            {"number": 1, "source_attempt": attempt_id, "run_config_version": version},
            {"number": 2, "source_attempt": "b" * 32, "run_config_version": version},
        ]
    }
    assert PLANTED["revision label"] not in json.dumps(listed.content)
    assert PLANTED["score axis"] not in json.dumps(listed.content)


def test_forks_are_listed_by_identifier_with_their_origin_and_creation_time_and_never_a_title(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        none = reply.call("list_forks")
        version, attempt_id = judged_attempt(studio, baseline, engine)
        fork_id = retitled_fork(studio, attempt_id)
        created = json.loads((fork_directory(baseline.path, fork_id) / "fork.json").read_text())["created_at"]

        listed = reply.call("list_forks")

    assert none.refused is False and none.content == {"forks": []}
    assert listed.refused is False
    forks: Any = listed.content["forks"]
    assert len(forks) == 1
    fork = forks[0]
    assert {key: fork[key] for key in fork if key != "created_at"} == {
        "state": "ready",
        "fork_id": fork_id,
        "origin_attempt_id": attempt_id,
        "run_config_version": version,
    }
    assert datetime.fromisoformat(fork["created_at"]) == datetime.fromisoformat(created)
    assert PLANTED["fork title"] not in json.dumps(listed.content)


def test_a_damaged_fork_is_named_as_damaged_by_identifier_with_no_raw_error_text_and_the_others_still_list(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)
        healthy = retitled_fork(studio, attempt_id)
        damaged = "f" + "0" * 24
        (fork_directory(baseline.path, damaged)).mkdir(parents=True)
        (fork_directory(baseline.path, damaged) / "fork.json").write_text("{" + RAW_RECORD)

        listed = reply.call("list_forks")

    assert listed.refused is False
    forks = listed.content["forks"]
    assert isinstance(forks, list)
    assert [(fork["state"], fork["fork_id"]) for fork in forks] == [("ready", healthy), ("damaged", damaged)]
    assert forks[1] == {"state": "damaged", "fork_id": damaged}
    assert RAW_RECORD not in json.dumps(listed.content) + caplog.text


def test_a_fork_directory_whose_name_is_not_an_identifier_does_not_fail_the_list_and_its_name_never_reaches_the_agent(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    odd = "odd name \u00e9 " + "x" * 20
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)
        healthy = retitled_fork(studio, attempt_id)
        (fork_directory(baseline.path, odd)).mkdir(parents=True)
        (fork_directory(baseline.path, odd) / "fork.json").write_text("{" + RAW_RECORD)

        listed = reply.call("list_forks")

    assert listed.refused is False
    forks = listed.content["forks"]
    assert isinstance(forks, list)
    assert [fork["fork_id"] for fork in forks] == [healthy]
    assert "odd name" not in json.dumps(listed.content)


def test_the_reader_projects_a_fork_record_whose_name_is_not_an_identifier_as_damaged_under_a_placeholder() -> None:
    class Records:
        async def fork_records(self) -> list[ReadyForkRecord | DamagedForkRecord]:
            return [
                ReadyForkRecord(
                    "odd ready \u00e9", "ab" * 16, "cd" * 16, datetime.fromisoformat("2026-01-01T00:00:00+00:00")
                ),
                DamagedForkRecord("odd damaged " + "z" * 130),
                DamagedForkRecord("f" + "0" * 24),
            ]

    reader = EvidenceReader(None, None, None, lambda: Records())  # type: ignore[arg-type]

    listed = [fork.model_dump(mode="json") for fork in asyncio.run(reader.forks())]

    assert listed == [
        {"state": "damaged", "fork_id": "fork-1"},
        {"state": "damaged", "fork_id": "fork-2"},
        {"state": "damaged", "fork_id": "f" + "0" * 24},
    ]


def test_a_check_id_the_run_config_allows_but_that_is_not_an_identifier_leaves_the_result_readable_under_a_placeholder(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    odd = "caf\u00e9 floor " + "y" * 130
    config = complete_run_config()
    config["evaluation"]["checks"][0]["id"] = odd  # type: ignore[index]
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine, config)

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False
    body: Any = result.content["result"]
    assert [verdict["check_id"] for verdict in body["verdicts"]] == ["check-1"]
    assert body["verdicts"][0]["verdict"] == "passed"
    assert "floor" not in json.dumps(result.content)


def test_a_failure_to_read_what_a_projection_needs_is_a_refusal_in_words_logged_by_class_and_the_project_carries_on(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine)
        record = state_dir(baseline.path) / "attempts" / attempt_id / "attempt.json"
        record.write_text("{" + RAW_RECORD)
        unreadable_attempt = reply.call("read_result", {"attempt_id": attempt_id})
        revisions_of(baseline, version, attempt_id)
        plumb_revision(
            baseline.path, number=3, attempt_id=attempt_id, version=version, record=("{" + RAW_RECORD).encode()
        )
        unreadable_main = reply.call("list_main_revisions")
        carried_on = reply.call("list_references")
        thread = studio.get(THREAD)

    for result in (unreadable_attempt, unreadable_main):
        assert result.refused is True
        reason, message = refusal(result.content)
        assert reason == "unavailable"
        assert_in_words(message)
        assert RAW_RECORD not in json.dumps(result.content)
    assert RAW_RECORD not in caplog.text
    assert carried_on.refused is False and thread.status_code == 200


@pytest.mark.parametrize("registered", [False, True], ids=["unregistered", "registered"])
def test_after_the_agent_calls_every_operation_no_planted_value_reaches_it_and_nothing_is_withheld_by_the_backstop(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Any,
    registered: bool,
) -> None:
    caplog.set_level(logging.DEBUG)
    wrap = (lambda marker: f"{marker} {CANARY}") if registered else (lambda marker: marker)
    plant_reference(baseline.path, purpose=wrap(PURPOSE), filename=wrap(FILENAME))
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        if registered:
            assert register(studio, HANDLE, CANARY).status_code == 200
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(
            studio, baseline, engine, config_planting(wrap(PURPOSE)), WORKFLOW
        )
        plant_result(baseline, attempt_id)
        retitled_fork(studio, attempt_id, wrap(PLANTED["fork title"]))
        revisions_of(baseline, version, attempt_id)
        arguments: dict[str, object | None] = {
            "list_references": None,
            "read_proposal_version": {"version_id": version},
            "draft_run_config": None,
            "list_trusted_handles": None,
            "read_result": {"attempt_id": attempt_id},
            "list_main_revisions": None,
            "list_forks": None,
            "list_installed_resources": {"kind": None},
        }
        assert set(arguments) == set(OPERATION_NAMES)
        results = {name: reply.call(name, arguments[name]) for name in OPERATION_NAMES if name != "draft_run_config"}

    shown = {name: json.dumps(result.content) for name, result in results.items()}
    for name, result in results.items():
        assert result.refused is False, name  # the fields are gone, so the backstop has nothing to withhold
    planted = {**PLANTED, "host path": str(tmp_path), "resolved host path": str(tmp_path.resolve())}
    leaks = [(name, field) for name, text in shown.items() for field, value in planted.items() if value in text]
    assert leaks == []
    if registered:
        assert [name for name, text in shown.items() if CANARY in text] == []
    assert CANARY not in caplog.text
