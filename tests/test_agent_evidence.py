"""The agent reads recorded evidence through projections of identifiers, closed vocabularies and numbers, through real
routes and real Git, with the engine a substitute process and the Studio Agent runtime a fake. No real agent call. The
operations' wire contract is in `evidence_support`.
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

import pytest

from attempt_support import await_complete, fail_attempt, record_of, started_attempt
from baseline_support import (
    BaselineProject,
    SubstituteEngine,
    complete_run_config,
    open_studio,
)
from evidence_support import (
    PLANTED,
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
from fork_support import FORKS, fork_directory, parent_send, post_fork, state_dir
from main_support import plumb_revision
from substitute_engine import DIAGNOSTIC
from thread_support import THREAD
from trellis_studio.agent.evidence import DamagedForkRecord, EvidenceReader, ReadyForkRecord
from trellis_studio.agent.operations import OPERATION_NAMES
from trellis_studio.agent.prompt import render

SECOND = "cd" * 16
CREDENTIAL = "PLANT-credential-5b21"


def reply_in(studio: Any, agent: FakeAgent) -> FakeReply:
    assert parent_send(studio, "Look around").status_code == 202
    return agent.reply(1)


def refusal(content: dict[str, object]) -> tuple[object, object]:
    assert content["kind"] == "refused"
    return content["reason"], content["message"]


def assert_in_words(message: object) -> None:
    assert isinstance(message, str) and message.endswith(".") and " " in message


def test_the_prompt_names_every_operation() -> None:
    instructions = render()

    for name in OPERATION_NAMES:
        assert name in instructions, name


def test_a_result_is_read_with_its_scores_aggregates_detections_and_each_checks_recorded_words(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Any
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine)
        plant_result(baseline, attempt_id)
        retained = json.loads(record_of(baseline, attempt_id).read_text())["result"]

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False
    scores = retained["outputs"][0]["scores"]
    assert scores["aesthetic"] == 0.8125 and scores[PLANTED["score axis"]] == 0.25
    assert result.content == {
        "kind": "result",
        "attempt_id": attempt_id,
        "state": "complete",
        "run_config_version": version,
        "explanation": None,
        "explanation_text": None,
        "error_details": {"state": "not_recorded"},
        "result": {
            "evidence": "unrecorded",
            "qualifies": True,
            "aggregates": retained["aggregates"],
            "checks": {},
            "outputs": [
                {
                    "slot_id": "output-1",
                    "index": 1,
                    "status": "scored",
                    "scores": scores,
                    "detections": [
                        {"element": PLANTED["detection element"], "evidence": PLANTED["detection evidence"]}
                    ],
                    "checks": [],
                    "image": {"state": "available", "attempt_id": attempt_id, "slot_id": "output-1"},
                }
            ],
            "verdicts": [
                {
                    "check_id": "aesthetic-floor",
                    "label": "Aesthetic floor",
                    "kind": "required",
                    "scope": "per_output",
                    "measure": "aesthetic",
                    "threshold": {"kind": "score", "direction": "at_least", "value": 0.7},
                    "slot_id": "output-1",
                    "verdict": "passed",
                    "score": 0.8125,
                }
            ],
        },
    }
    shown = json.dumps(result.content)
    assert str(tmp_path) not in shown and str(tmp_path.resolve()) not in shown


def test_a_failed_run_is_read_as_its_explanation_in_words_missing_slots_and_what_the_engine_recorded(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Any
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        attempt_id = fail_attempt(studio, engine, baseline.commit())

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False
    assert result.content["state"] == "complete" and result.content["explanation"] == "comfyui_unreachable"
    assert result.content["explanation_text"] == (
        "ComfyUI could not be reached, so nothing was rendered. Start ComfyUI and run again."
    )
    assert result.content["error_details"] == {
        "state": "recorded",
        "phase": "unreachable",
        "code": "comfy_unreachable",
        "message": DIAGNOSTIC,
        "node_id": None,
        "prose": None,
    }
    body: Any = result.content["result"]
    assert (body["evidence"], body["qualifies"], body["aggregates"]) == ("unrecorded", False, None)
    assert body["outputs"] == [
        {
            "slot_id": "output-1",
            "index": 1,
            "status": "missing",
            "scores": None,
            "detections": None,
            "checks": None,
            "image": {"state": "unavailable"},
        }
    ]
    assert [(row["check_id"], row["verdict"], row["score"]) for row in body["verdicts"]] == [
        ("aesthetic-floor", "unverified", None)
    ]
    shown = json.dumps(result.content)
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


def test_forks_are_listed_by_identifier_with_their_title_origin_and_creation_time(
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
        "title": PLANTED["fork title"],
        "origin_attempt_id": attempt_id,
        "run_config_version": version,
    }
    assert datetime.fromisoformat(fork["created_at"]) == datetime.fromisoformat(created)


def test_a_fork_nobody_renamed_is_listed_under_the_title_the_operator_sees(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)
        fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
        shown_to_operator = [fork["title"] for fork in studio.get(FORKS).json()["forks"]]

        listed = reply.call("list_forks")

    forks: Any = listed.content["forks"]
    assert [(fork["fork_id"], fork["title"]) for fork in forks] == [(fork_id, shown_to_operator[0])]
    assert shown_to_operator[0].strip()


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


def test_a_directory_that_is_not_a_fork_does_not_fail_the_list_and_the_forks_beside_it_still_list(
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


def test_the_reader_lists_a_malformed_fork_record_as_damaged_under_the_name_the_record_has() -> None:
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
        {"state": "damaged", "fork_id": "odd ready \u00e9"},
        {"state": "damaged", "fork_id": "odd damaged " + "z" * 130},
        {"state": "damaged", "fork_id": "f" + "0" * 24},
    ]


def test_a_check_id_and_label_with_spaces_and_unicode_are_read_exactly_as_recorded(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    odd = "caf\u00e9 floor " + "y" * 130
    config = complete_run_config()
    config["evaluation"]["checks"][0]["id"] = odd  # type: ignore[index]
    config["evaluation"]["checks"][0]["label"] = "Aesth\u00e9tic floor \u2014 \u7f8e"  # type: ignore[index]
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine, config)

        result = reply.call("read_result", {"attempt_id": attempt_id})

    assert result.refused is False
    body: Any = result.content["result"]
    assert [verdict["check_id"] for verdict in body["verdicts"]] == [odd]
    assert body["verdicts"][0]["label"] == "Aesth\u00e9tic floor \u2014 \u7f8e"
    assert body["verdicts"][0]["verdict"] == "passed"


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


def test_a_main_revision_is_read_with_its_recorded_check_labels_scores_detections_and_aggregates(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine)
        revisions_of(baseline, version, attempt_id)

        first = reply.call("read_main_revision", {"number": 1})
        missing = reply.call("read_main_revision", {"number": 9})
        malformed = reply.call("read_main_revision", {"number": "first"})

    assert first.refused is False
    assert first.content == {
        "kind": "revision",
        "number": 1,
        "source_attempt": attempt_id,
        "run_config_version": version,
        "evaluation_version": "ev-1",
        "verdicts": [
            {
                "check_id": "aesthetic-floor",
                "label": PLANTED["revision label"],
                "kind": "required",
                "scope": "per_output",
                "slot_id": "output-1",
                "verdict": "passed",
            }
        ],
        "outputs": [
            {
                "slot_id": "output-1",
                "index": 1,
                "status": "scored",
                "scores": {PLANTED["score axis"]: 0.9},
                "detections": [{"element": PLANTED["detection element"], "evidence": PLANTED["detection evidence"]}],
                "image": {"state": "unavailable"},
            }
        ],
        "aggregates": {PLANTED["score axis"]: 0.9},
    }
    assert (missing.refused, missing.content["reason"]) == (True, "not_found")
    assert (malformed.refused, malformed.content["reason"]) == (True, "invalid_input")
    assert_in_words(missing.content["message"])


def test_a_main_revision_that_cannot_be_read_is_refused_in_words_and_the_other_revisions_still_read(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine)
        revisions_of(baseline, version, attempt_id)
        broken = {"format": 1, "outputs": RAW_RECORD}
        plumb_revision(baseline.path, number=3, attempt_id=attempt_id, version=version, evidence=broken)

        unreadable = reply.call("read_main_revision", {"number": 3})
        readable = reply.call("read_main_revision", {"number": 1})

    assert unreadable.refused is True and unreadable.content["reason"] == "unavailable"
    assert_in_words(unreadable.content["message"])
    assert RAW_RECORD not in json.dumps(unreadable.content) + caplog.text
    assert readable.refused is False


def test_after_the_agent_calls_every_operation_no_host_path_or_service_credential_reaches_it_or_the_logs(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("ANTHROPIC_API_KEY", CREDENTIAL)
    monkeypatch.setenv("COMFYUI_API_KEY", CREDENTIAL)
    plant_reference(baseline.path)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = reply_in(studio, agent)
        version, attempt_id = judged_attempt(studio, baseline, engine, config_planting(), WORKFLOW)
        plant_result(baseline, attempt_id)
        retitled_fork(studio, attempt_id)
        revisions_of(baseline, version, attempt_id)
        arguments: dict[str, object | None] = {
            "list_references": None,
            "read_proposal_version": {"version_id": version},
            "draft_run_config": None,
            "read_result": {"attempt_id": attempt_id},
            "list_main_revisions": None,
            "list_forks": None,
            "list_installed_resources": {"kind": None},
            "read_workflow_text": {"version_id": version, "offset": None},
            "read_main_revision": {"number": 1},
            "read_image": {"attempt_id": attempt_id, "slot_id": "output-1", "reference_id": None},
        }
        assert set(arguments) == set(OPERATION_NAMES)
        results = {name: reply.call(name, arguments[name]) for name in OPERATION_NAMES if name != "draft_run_config"}

    shown = {name: json.dumps(result.content) for name, result in results.items()}
    for name, result in results.items():
        assert result.refused is False, name
    private = {"host path": str(tmp_path), "resolved host path": str(tmp_path.resolve()), "credential": CREDENTIAL}
    leaks = [(name, field) for name, text in shown.items() for field, value in private.items() if value in text]
    assert leaks == []
    assert CREDENTIAL not in caplog.text
