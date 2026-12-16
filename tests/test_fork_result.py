"""Forking a recorded result into an idle workspace (slice #170, R1 to R4 and the view of R8), through real routes and
real Git, with the thread run by the real thread and the fake agent, and the engine a substitute process. No real
render. The wire contract is stated in `fork_support`.

- R1: a result is forkable when its attempt has a retained result, complete or interrupted, qualifying or not. The
  attempt view says so with `can_fork`. A running attempt is refused in words and the same request works once it ends.
- R2: the fork holds the run config version the attempt ran (never the Integration tip), handles to the output slots,
  and reference bindings by identity. A gone image is unavailable, a slot that was missing stays missing, and a gone
  reference file is unavailable and never substituted. No image bytes and no scores are copied.
- R3 and R4: the fork's turn log is the source's first N records, verbatim, then one divider. An empty position, an
  unknown one and one beyond the source log fork from the start and say which case applies.
"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from attempt_support import approve, check
from baseline_support import (
    EVALUATION_VERSION,
    REFERENCE,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    open_studio,
    wait_until,
)
from conftest import git
from fake_agent import FakeAgent
from fork_support import (
    FORKS,
    edit_record,
    error_of,
    failed_attempt,
    finish_attempt,
    fork_directory,
    fork_entries,
    fork_id_for,
    fork_ref,
    get_fork,
    integration_entries,
    integration_log,
    interrupt_attempt,
    post_fork,
    refs_of,
    snapshot,
    state_dir,
    stored_lines,
)
from position_support import EMPTY, at_revision, converse, thread_revision
from qualification_support import at_least
from substitute_engine import fake_png
from thread_support import THREAD

ATTEMPT = "/api/project/attempts"


def attempt_view(studio: TestClient, attempt_id: str) -> dict[str, Any]:
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()
    return body


@pytest.mark.parametrize("kind", ["qualifying", "failed", "interrupted"])
def test_a_retained_result_is_forkable_whether_or_not_it_qualifies_or_finished(
    baseline: BaselineProject, engine: SubstituteEngine, kind: str
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        make = {"qualifying": finish_attempt, "failed": failed_attempt, "interrupted": interrupt_attempt}[kind]
        attempt_id = make(studio, engine, version)
        assert attempt_view(studio, attempt_id)["can_fork"] is True

        response = post_fork(studio, "request-0001", attempt_id)

        assert response.status_code == 200
        assert response.json()["origin"]["attempt_id"] == attempt_id
        assert response.json()["status"] == "idle"
    assert engine.launch_count() == 1


def test_a_running_attempt_is_refused_in_words_and_the_same_request_works_once_it_has_a_result(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        assert attempt_view(studio, attempt_id)["can_fork"] is False
        before = (snapshot(state_dir(baseline.path)), refs_of(baseline.path))

        refused = post_fork(studio, "request-0001", attempt_id)

        status, kind, message = error_of(refused)
        assert (status, kind) == (409, "fork_source_running")
        assert len(message.split()) >= 4
        assert (snapshot(state_dir(baseline.path)), refs_of(baseline.path)) == before

        engine.release_render()
        wait_until(lambda: attempt_view(studio, attempt_id)["state"] == "complete", "the attempt to complete")
        assert attempt_view(studio, attempt_id)["can_fork"] is True
        assert post_fork(studio, "request-0001", attempt_id).status_code == 200


@pytest.mark.parametrize("attempt_id", ["0" * 32, "..%2Fx"])
def test_something_that_is_not_a_recorded_attempt_is_refused_in_words_and_changes_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, attempt_id: str
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        before = (snapshot(state_dir(baseline.path)), refs_of(baseline.path))

        refused = post_fork(studio, "request-0001", attempt_id)

        status, kind, message = error_of(refused)
        assert (status, kind) == (404, "attempt_not_found")
        assert len(message.split()) >= 4
        assert (snapshot(state_dir(baseline.path)), refs_of(baseline.path)) == before


def test_a_fork_holds_the_attempts_own_version_slot_handles_and_references_never_the_current_tip_or_any_bytes(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch, engine)
    config = batch_config(check("floor", "aesthetic", at_least(0.5)))
    version = baseline.commit(config)
    engine.report(outputs=[{"scores": {"aesthetic": 0.9}}, {"scores": {"aesthetic": 0.9}}, {"status": "missing"}])
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        newer = baseline.commit(batch_config(check("ceiling", "aesthetic", at_least(0.1)), seeds=(5, 6, 7)))
        assert baseline.newest() == newer != version

        first = post_fork(studio, "request-0001", attempt_id).json()
        assert [reference["state"] for reference in first["references"]] == ["available"]

        (state_dir(baseline.path) / "attempts" / attempt_id / "outputs" / "output-2.png").unlink()
        (state_dir(baseline.path) / "references" / REFERENCE / "media").unlink()
        shown = post_fork(studio, "request-0002", attempt_id).json()
        image = studio.get(shown["outputs"][0]["image_url"])
        listed = studio.get(f"{FORKS}/{shown['fork_id']}/proposal/versions").json()["versions"]
        stored = studio.get(f"{FORKS}/{shown['fork_id']}/proposal/versions/{version}").json()

    assert shown["fork_id"] == fork_id_for("request-0002")
    assert shown["proposal_version"] == version
    assert git(baseline.path, "rev-parse", fork_ref(shown["fork_id"])) == version
    assert listed[0]["id"] == version
    assert stored["run_config"]["evaluation"]["version"] == EVALUATION_VERSION
    assert stored["run_config"]["budget"]["seeds"] == [11, 22, 33]
    assert stored["run_config"]["budget"]["output_count"] == 3
    assert shown["outputs"] == [
        {
            "state": "available",
            "attempt_id": attempt_id,
            "slot_id": "output-1",
            "index": 1,
            "image_url": f"{ATTEMPT}/{attempt_id}/outputs/output-1/image",
        },
        {"state": "unavailable", "attempt_id": attempt_id, "slot_id": "output-2", "index": 2},
        {"state": "missing", "attempt_id": attempt_id, "slot_id": "output-3", "index": 3, "status": "missing"},
    ]
    assert image.content == fake_png(11)
    assert shown["references"] == [
        {"reference_id": REFERENCE, "slot": "style_ref", "purpose": "structure", "state": "unavailable"}
    ]
    assert attempt_id[:8] in shown["title"]
    assert shown["link"] == f"/forks/{shown['fork_id']}"
    assert shown["origin"] == {"attempt_id": attempt_id, "link": f"/results/{attempt_id}"}
    assert shown["status"] == "idle"
    assert not any(("approve" in key or "run_again" in key) for key in shown)
    # Handles only: the fork's directory holds a log and a record, no image, no score and no reference media.
    directory = fork_directory(baseline.path, shown["fork_id"])
    assert sorted(path.name for path in directory.rglob("*") if path.is_file()) == ["fork.json", "turns.jsonl"]
    assert "0.9" not in (directory / "fork.json").read_text()


def scored_result(baseline: BaselineProject, engine: SubstituteEngine, studio: TestClient) -> str:
    return finish_attempt(studio, engine, baseline.commit())


def test_a_fork_copies_exactly_the_recorded_prefix_verbatim_then_a_divider_and_later_parent_messages_never_arrive(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        converse(studio, agent, 1, "First", "Answer one.")
        at_approval = integration_entries(studio)
        attempt_id = scored_result(baseline, engine, studio)
        assert attempt_view(studio, attempt_id)["conversation_position"] == at_revision(4)
        converse(studio, agent, 2, "Second", "Answer two.")
        assert thread_revision(studio) == 8

        shown = post_fork(studio, "request-0001", attempt_id).json()
        fork_id = shown["fork_id"]
        conversation = studio.get(f"{FORKS}/{fork_id}/conversation").json()

        assert shown["prefix"]["kind"] == "copied" and shown["prefix"]["records"] == 4
        assert shown["prefix"]["words"]
        assert conversation["id"] == fork_id
        assert conversation["revision"] == 5  # the copy and the divider count in the fork's own positions
        assert conversation["entries"][:2] == at_approval
        divider = conversation["entries"][2]
        assert len(conversation["entries"]) == 3
        assert divider["kind"] == "fork_divider"
        assert divider["origin"] == {"attempt_id": attempt_id, "link": f"/results/{attempt_id}"}
        assert divider["position"] == at_revision(4)
        assert divider["prefix"]["kind"] == "copied"

        stored = stored_lines(fork_directory(baseline.path, fork_id) / "turns.jsonl")
        assert stored[:4] == stored_lines(integration_log(baseline.path))[:4]
        assert json.loads(stored[4]) == {
            "kind": "fork_divider",
            "origin_attempt_id": attempt_id,
            "position": at_revision(4),
            "prefix": {"kind": "copied", "records": 4},
        }
        assert len(stored) == 5

        converse(studio, agent, 3, "Third after the fork", "Answer three.")
        assert thread_revision(studio) == 12
        assert fork_entries(studio, fork_id) == conversation["entries"]
        assert stored_lines(fork_directory(baseline.path, fork_id) / "turns.jsonl") == stored
    assert agent.requests and len(agent.requests) == 3  # forking asked the agent nothing


def test_a_position_recorded_mid_reply_forks_that_reply_as_partial_and_never_continues_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        assert studio.post(f"{THREAD}/messages", json={"text": "Describe it"}).status_code == 202
        reply = agent.reply(1)
        reply.emit("Par")
        wait_until(lambda: thread_revision(studio) == 3, "the reply's first text to be recorded")
        attempt_id = scored_result(baseline, engine, studio)
        assert attempt_view(studio, attempt_id)["conversation_position"] == at_revision(3)
        reply.emit("ent")
        reply.complete()
        wait_until(lambda: integration_entries(studio)[-1]["state"] == "completed", "the reply to complete")

        shown = post_fork(studio, "request-0001", attempt_id).json()
        shown_entries = fork_entries(studio, shown["fork_id"])

    assert [entry["kind"] for entry in shown_entries] == ["operator", "agent", "fork_divider"]
    assert (shown_entries[1]["state"], shown_entries[1]["text"]) == ("partial", "Par")
    assert shown["prefix"]["records"] == 3


@pytest.mark.parametrize("case", ["empty", "unknown", "beyond"])
def test_an_empty_unknown_or_out_of_range_position_forks_from_the_start_and_says_which(
    baseline: BaselineProject, engine: SubstituteEngine, case: str
) -> None:
    agent = FakeAgent()
    version = baseline.commit()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        if case != "empty":
            converse(studio, agent, 1, "Before approval")
        attempt_id = finish_attempt(studio, engine, version)
        if case == "empty":
            converse(studio, agent, 1, "After approval")
        if case == "unknown":
            edit_record(baseline, attempt_id, lambda body: body.pop("conversation_position"))
        if case == "beyond":
            edit_record(baseline, attempt_id, lambda body: body.update(conversation_position=at_revision(9)))
        source = snapshot(state_dir(baseline.path) / "threads" / "integration")

        shown = post_fork(studio, "request-0001", attempt_id).json()
        conversation = studio.get(f"{FORKS}/{shown['fork_id']}/conversation").json()

        expected = {
            "empty": ({"kind": "empty"}, EMPTY),
            "unknown": ({"kind": "unknown_position"}, {"kind": "unknown"}),
            "beyond": ({"kind": "beyond_log", "recorded": 9, "held": 4}, at_revision(9)),
        }[case]
        notice = {key: value for key, value in shown["prefix"].items() if key != "words"}
        assert notice == expected[0]
        assert shown["prefix"]["words"]
        if case == "unknown":
            assert "unknown" in shown["prefix"]["words"].lower()
        if case == "beyond":
            assert "9" in shown["prefix"]["words"] and "4" in shown["prefix"]["words"]
        assert conversation["revision"] == 1
        assert [entry["kind"] for entry in conversation["entries"]] == ["fork_divider"]
        assert conversation["entries"][0]["position"] == expected[1]
        assert len(stored_lines(fork_directory(baseline.path, shown["fork_id"]) / "turns.jsonl")) == 1
        assert snapshot(state_dir(baseline.path) / "threads" / "integration") == source
        assert get_fork(studio, shown["fork_id"]).json() == shown
