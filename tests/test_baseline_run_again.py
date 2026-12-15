"""Run again after a failed or interrupted attempt (slice #130, R1-R4 and R6), through real routes and real Git, with
the substitute engine as a separate process. No real render.

Wire contract (Pydantic owns it; the generated OpenAPI document and TypeScript types are regenerated, never edited).

- `POST /api/project/attempts/{attempt_id}/run-again`, no body, answers the attempt view of the attempt it recorded, or
  of the one it recorded earlier. The attempt named is the one the operator saw fail or stop.
  - If that attempt already has a successor (an attempt recorded by an earlier Run again on it), the answer is the
    successor, whatever its state and whatever else has changed since. Retries, double clicks and simultaneous requests
    therefore record one attempt and return it to every caller, as Approve does for a version.
  - Otherwise the attempt is the latest of its version and is judged in this order: an unknown attempt is
    `attempt_not_found` (404); a version that is not the current one is `version_not_current` (409), the refusal Approve
    gives; a running attempt is `branch_has_active_attempt` (409); an attempt that finished successfully is
    `attempt_not_failed` (409, new). A refusal launches nothing and records nothing.
- A16 (PROVISIONAL, kept in one place in the attempt store): an attempt is *failed* when it is complete and none of its
  slots is scored, which is the run that ended without usable output (A9) and also a run whose every output failed to
  render. A complete attempt with at least one scored slot is a successful finish even when it does not qualify. An
  interrupted attempt is eligible too. The lead has not defined "failed"; the story says "failed or interrupted".
- `AttemptView` gains `failed: bool`, true only for a complete attempt that is failed by A16. An interrupted attempt has
  `state` `interrupted` and `failed` false.
- `RunConfigView` gains `attempts: [{attempt_id, link}]`, every attempt of the current version, oldest first, and
  `can_run_again: bool`, the server's answer for the latest attempt after reconciling it with the engine. `attempt_id`
  becomes the latest attempt of the version, and stays null when there is none. Approve still answers the first.
- Reading a view never launches anything. An attempt recorded as running whose engine is gone is reconciled to
  interrupted before Run again judges it, whether the view or Run again reads it first.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from baseline_support import (
    WORKFLOW_BYTES,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    complete_run_config,
    open_studio,
)
from conftest import git
from substitute_engine import fake_png
from test_baseline_approval import approve, await_complete
from test_baseline_qualification import at_least, check, config_with
from test_baseline_restart import RUN_CONFIG, await_state, await_status, record_of, started_attempt, view


def run_again(studio: TestClient, attempt_id: str) -> Response:
    return studio.post(f"/api/project/attempts/{attempt_id}/run-again")


def error_kind(response: Response) -> str:
    return str(response.json()["error"]["kind"])


def fail_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> str:
    """Approve and let the engine end without usable output; the attempt is complete and failed."""
    engine.report(ending="failed")
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(1)
    engine.release_render()
    await_complete(studio, attempt_id)
    return attempt_id


def links(config: dict[str, Any]) -> list[tuple[str, str]]:
    return [(a["attempt_id"], a["link"]) for a in config["attempts"]]


def test_run_again_on_a_failed_attempt_records_a_new_attempt_and_leaves_the_earlier_one_untouched(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        original = view(studio, first_id)
        record = record_of(baseline, first_id).read_bytes()
        shown = studio.get(RUN_CONFIG).json()
        studio.get(RUN_CONFIG)
        view(studio, first_id)
        assert engine.launch_count() == 1  # reading a failed attempt never starts another

        engine.report()
        response = run_again(studio, first_id)

        assert shown["can_run_again"] is True
        assert shown["attempt_id"] == first_id
        assert links(shown) == [(first_id, f"/results/{first_id}")]
        assert original["state"] == "complete" and original["failed"] is True
        assert response.status_code == 200
        second = response.json()
        assert second["attempt_id"] != first_id
        assert second["state"] == "running"
        assert second["failed"] is False
        assert second["link"] == f"/results/{second['attempt_id']}"
        assert second["run_config_version"] == version
        assert (second["seeds"], second["output_count"], second["bindings"]) == (
            original["seeds"],
            original["output_count"],
            original["bindings"],
        )
        launches = {launch.run_id: launch for launch in engine.await_launches(2)}
        assert set(launches) == {first_id, second["attempt_id"]}
        assert launches[second["attempt_id"]].workflow == WORKFLOW_BYTES
        assert launches[second["attempt_id"]].seeds == [1234]
        finished = await_complete(studio, second["attempt_id"])
        assert [slot["status"] for slot in finished["result"]["slots"]] == ["scored"]
        assert finished["failed"] is False
        assert view(studio, first_id) == original
        assert record_of(baseline, first_id).read_bytes() == record
    assert engine.launch_count() == 2


def test_an_attempt_whose_only_output_failed_evaluation_with_an_image_is_failed_and_can_be_run_again(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """A16, confirmed by the lead: an output that kept its image but was never scored is not a scored slot, so a
    complete attempt with no other output is failed and Run again is offered and allowed."""
    version = baseline.commit()
    engine.report(outputs=[{"status": "evaluation_failed_with_image"}])
    with open_studio(baseline.path, engine) as studio:
        first_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        finished = await_complete(studio, first_id)
        shown = studio.get(RUN_CONFIG).json()

        engine.report()
        response = run_again(studio, first_id)

    assert [slot["status"] for slot in finished["result"]["slots"]] == ["evaluation_failed_with_image"]
    assert finished["result"]["slots"][0]["image"]["kind"] == "available"
    assert finished["state"] == "complete" and finished["failed"] is True
    assert shown["can_run_again"] is True
    assert response.status_code == 200
    assert response.json()["attempt_id"] != first_id
    assert response.json()["state"] == "running"


def test_run_again_on_an_interrupted_attempt_keeps_its_outputs_and_record_as_they_were(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch)
    engine.report(crash_after=2)
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as studio:
        first_id, run_dir, run_id = started_attempt(studio, engine, version)
        engine.release_render()
        await_status(run_dir, state="running", completed=2)
        engine.release_exit()
        assert engine.await_exit(run_id) == 1
        interrupted = await_state(studio, first_id, "interrupted")
        kept = [studio.get(slot["image"]["url"]).content for slot in interrupted["result"]["slots"][:2]]
        record = record_of(baseline, first_id).read_bytes()
        shown = studio.get(RUN_CONFIG).json()

        engine.report()
        response = run_again(studio, first_id)

        assert interrupted["failed"] is False
        assert shown["can_run_again"] is True and shown["attempt_id"] == first_id
        assert response.status_code == 200
        second_id = response.json()["attempt_id"]
        assert second_id != first_id
        finished = await_complete(studio, second_id)
        assert [slot["status"] for slot in finished["result"]["slots"]] == ["scored"] * 3
        assert all(second_id in slot["image"]["url"] for slot in finished["result"]["slots"])
        assert view(studio, first_id) == interrupted
        assert [studio.get(slot["image"]["url"]).content for slot in interrupted["result"]["slots"][:2]] == kept
        assert kept == [fake_png(11), fake_png(22)]
        assert record_of(baseline, first_id).read_bytes() == record
    assert engine.launch_count() == 2


@pytest.mark.parametrize(
    "outputs",
    [None, [{"status": "render_failed"}]],
    ids=["the run ended without usable output", "every output failed to render"],
)
def test_a_complete_attempt_with_no_usable_output_is_failed_and_can_be_run_again(
    baseline: BaselineProject, engine: SubstituteEngine, outputs: list[dict[str, object]] | None
) -> None:
    version = baseline.commit()
    engine.report(ending="failed") if outputs is None else engine.report(outputs=outputs)
    with open_studio(baseline.path, engine) as studio:
        first_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        failed = await_complete(studio, first_id)
        shown = studio.get(RUN_CONFIG).json()

        engine.report()
        response = run_again(studio, first_id)

    assert failed["failed"] is True
    assert shown["can_run_again"] is True
    assert response.status_code == 200
    assert response.json()["attempt_id"] != first_id


def test_a_failed_attempt_is_run_again_only_through_the_one_route(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    """Nothing but Run again records another attempt: neither Approve nor any read does."""
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        again = approve(studio, version)
        studio.get(RUN_CONFIG)
        view(studio, first_id)
        assert again.json()["attempt_id"] == first_id
    assert engine.launch_count() == 1


@pytest.mark.parametrize("case", ["qualifies", "does not qualify", "partial batch"])
def test_run_again_is_refused_for_an_attempt_that_finished_successfully_even_when_it_does_not_qualify(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    if case == "qualifies":
        config = complete_run_config()
    elif case == "does not qualify":
        config = config_with(check("floor", "aesthetic", at_least(0.99)))
    else:
        allow_outputs(3, monkeypatch)
        config = batch_config(check("floor", "aesthetic", at_least(0.5)))
        engine.report(outputs=[{}, {"status": "render_failed"}, {"status": "absent"}])
    version = baseline.commit(config)
    with open_studio(baseline.path, engine) as studio:
        first_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        engine.release_render()
        finished = await_complete(studio, first_id)
        before = record_of(baseline, first_id).read_bytes()

        refused = run_again(studio, first_id)
        shown = studio.get(RUN_CONFIG).json()

    assert finished["failed"] is False
    assert finished["result"]["qualification"]["qualifies"] is (case == "qualifies")
    assert refused.status_code == 409
    assert error_kind(refused) == "attempt_not_failed"
    assert "finished successfully" in refused.json()["error"]["message"]
    assert shown["can_run_again"] is False
    assert shown["attempt_id"] == first_id
    assert record_of(baseline, first_id).read_bytes() == before
    assert engine.launch_count() == 1


def test_run_again_is_refused_while_the_attempt_is_running(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)

        refused = run_again(studio, first_id)
        shown = studio.get(RUN_CONFIG).json()

        assert refused.status_code == 409
        assert error_kind(refused) == "branch_has_active_attempt"
        assert "running" in refused.json()["error"]["message"]
        assert shown["can_run_again"] is False
        engine.release_render()
        await_complete(studio, first_id)
    assert engine.launch_count() == 1


def test_run_again_is_refused_for_an_attempt_that_does_not_exist(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get(RUN_CONFIG).json()
        refused = [run_again(studio, attempt_id) for attempt_id in ("no-such-attempt", "0" * 32)]

    assert shown["attempt_id"] is None and shown["attempts"] == [] and shown["can_run_again"] is False
    assert [response.status_code for response in refused] == [404, 404]
    assert {error_kind(response) for response in refused} == {"attempt_not_found"}
    assert engine.launch_count() == 0


def test_run_again_is_refused_for_a_version_that_is_not_the_current_one_with_the_stale_refusal_of_approve(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        current = baseline.commit(complete_run_config(budget={"seeds": [7], "output_count": 1}))
        engine.report()

        refused = run_again(studio, first_id)
        shown = studio.get(RUN_CONFIG).json()
        stale_approval = approve(studio, current)
        engine.await_launches(2)

    assert refused.status_code == 409
    assert error_kind(refused) == "version_not_current"
    assert shown["version"] == current
    assert shown["attempts"] == [] and shown["attempt_id"] is None and shown["can_run_again"] is False
    assert stale_approval.status_code == 200  # the new version is approvable, which is Approve's business
    assert engine.launch_count() == 2


def test_retrying_run_again_returns_the_attempt_it_recorded_and_launches_once(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        engine.report()

        first = run_again(studio, first_id)
        second = run_again(studio, first_id)
        second_id = first.json()["attempt_id"]
        await_complete(studio, second_id)
        third = run_again(studio, first_id)  # the successor finished successfully, and is still the answer

        assert [r.status_code for r in (first, second, third)] == [200, 200, 200]
        assert second.json()["attempt_id"] == second_id == third.json()["attempt_id"]
    assert engine.launch_count() == 2


def test_simultaneous_run_again_requests_record_one_attempt_and_return_it_to_both(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    competitors = 8
    together = threading.Barrier(competitors)

    def run_again_together() -> Response:
        together.wait()
        return run_again(studio, first_id)

    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        engine.report()
        with ThreadPoolExecutor(competitors) as pool:
            responses = [future.result() for future in [pool.submit(run_again_together) for _ in range(competitors)]]
        assert {response.status_code for response in responses} == {200}
        recorded = {response.json()["attempt_id"] for response in responses}
        assert len(recorded) == 1 and first_id not in recorded
        shown = studio.get(RUN_CONFIG).json()
        assert [attempt_id for attempt_id, _ in links(shown)] == [first_id, *recorded]
        await_complete(studio, recorded.pop())
    assert engine.launch_count() == 2


def test_a_branch_keeps_one_active_attempt_while_a_run_again_runs_and_approve_still_returns_the_original(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id, _, run_id = started_attempt(studio, engine, version)
        engine.kill(run_id)
        await_state(studio, first_id, "interrupted")
        engine.await_exit(run_id)

        second_id = run_again(studio, first_id).json()["attempt_id"]
        engine.await_launches(2)
        again_from_second = run_again(studio, second_id)
        newer = baseline.commit(complete_run_config(budget={"seeds": [99], "output_count": 1}))
        newer_refused = approve(studio, newer)
        approved_again = approve(studio, version)
        again_from_first = run_again(studio, first_id)

        assert second_id != first_id
        assert again_from_second.status_code == 409 and error_kind(again_from_second) == "branch_has_active_attempt"
        assert newer_refused.status_code == 409 and error_kind(newer_refused) == "branch_has_active_attempt"
        assert approved_again.json()["attempt_id"] == first_id  # the original, whatever Run again recorded
        assert again_from_first.json()["attempt_id"] == second_id
        engine.release_render()
        await_complete(studio, second_id)
    assert engine.launch_count() == 2


def test_several_attempts_of_a_version_are_each_reachable_by_link_the_latest_is_named_and_approve_returns_the_first(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        first_id = fail_attempt(studio, engine, version)
        second_id = run_again(studio, first_id).json()["attempt_id"]
        await_complete(studio, second_id)
        third_id = run_again(studio, second_id).json()["attempt_id"]
        await_complete(studio, third_id)
        engine.report()
        fourth_id = run_again(studio, third_id).json()["attempt_id"]
        await_complete(studio, fourth_id)
        ids = [first_id, second_id, third_id, fourth_id]

        shown = studio.get(RUN_CONFIG).json()
        approved = approve(studio, version)
        by_successor = [run_again(studio, earlier).json()["attempt_id"] for earlier in ids[:3]]

    assert len(set(ids)) == 4
    assert links(shown) == [(attempt_id, f"/results/{attempt_id}") for attempt_id in ids]
    assert shown["attempt_id"] == fourth_id
    assert shown["can_approve"] is False and shown["can_run_again"] is False
    assert approved.status_code == 200 and approved.json()["attempt_id"] == first_id
    assert by_successor == ids[1:]
    assert engine.launch_count() == 4

    git(baseline.path, "branch", "-m", "main", "renamed-after-run-again")
    with open_studio(baseline.path, engine) as reopened:
        after_restart = reopened.get(RUN_CONFIG).json()
        states = [(view(reopened, attempt_id)["attempt_id"], view(reopened, attempt_id)["state"]) for attempt_id in ids]
        results = [view(reopened, attempt_id)["result"]["slots"][0]["status"] for attempt_id in ids]

    assert links(after_restart) == links(shown) and after_restart["attempt_id"] == fourth_id
    assert states == [(attempt_id, "complete") for attempt_id in ids]
    assert results == ["missing", "missing", "missing", "scored"]
    assert engine.launch_count() == 4


@pytest.mark.parametrize("read_first", [True, False], ids=["the view reads it first", "run again reads it first"])
def test_an_attempt_recorded_as_running_whose_engine_died_offline_is_reconciled_before_run_again_judges_it(
    baseline: BaselineProject, engine: SubstituteEngine, read_first: bool
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        first_id, _, run_id = started_attempt(first, engine, version)
    engine.kill(run_id)
    engine.await_exit(run_id)

    with open_studio(baseline.path, engine) as reopened:
        if read_first:
            assert reopened.get(RUN_CONFIG).json()["can_run_again"] is True
        response = run_again(reopened, first_id)
        interrupted = view(reopened, first_id)

    assert response.status_code == 200
    assert response.json()["attempt_id"] != first_id
    assert interrupted["state"] == "interrupted"
    engine.await_launches(2)  # the engine records its launch only once its own process has started
    assert engine.launch_count() == 2


def test_an_attempt_recorded_as_running_whose_engine_finished_offline_is_a_success_and_is_not_run_again(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as first:
        first_id, run_dir, run_id = started_attempt(first, engine, version)
    engine.release_render()
    await_status(run_dir, state="succeeded")
    engine.await_exit(run_id)

    with open_studio(baseline.path, engine) as reopened:
        refused = run_again(reopened, first_id)
        shown = reopened.get(RUN_CONFIG).json()

    assert refused.status_code == 409 and error_kind(refused) == "attempt_not_failed"
    assert shown["can_run_again"] is False
    assert engine.launch_count() == 1


def test_the_run_again_route_is_a_post_on_an_attempt_and_takes_no_body(tmp_path: Path) -> None:
    from trellis_studio.app import create_app

    paths = create_app(web_root=tmp_path).openapi()["paths"]
    operation = paths["/api/project/attempts/{attempt_id}/run-again"]["post"]

    assert "requestBody" not in operation
    assert {"200", "404", "409"} <= set(operation["responses"])
