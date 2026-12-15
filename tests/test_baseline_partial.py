"""Partial and failed renders shown honestly (slice #96, R1-R4 and R6), through real routes with the substitute engine
as a separate process.

Wire contract (Pydantic owns it). Each entry of a complete attempt's `result.slots`, in slot order, has `slot_id`
(`output-<n>`), `index` (n) and a `status` from a closed vocabulary, and the rest of the entry depends on the status:

    scored                            scores {axis: number}, image
    evaluation_failed_with_image      image
    evaluation_failed_without_image   nothing more
    render_failed                     nothing more
    missing                           nothing more

`image` is `{kind: "available", url}` or `{kind: "unavailable"}`; a status that has no image has no `image` key. Nothing
absent is an empty object, zero or an empty list. The declared output count fixes the slots, so a slot is never
omitted or renumbered. No engine text appears anywhere in the response. An attempt whose run ended without usable
outputs is `complete` and has a result whose slots are all `missing`; its `evaluation_version` is the one the approved
run config declared, because no manifest reported one (assumption A8, PROVISIONAL).

The substitute engine supports the batches below because the tests lift the adapter's one-output capacity.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from baseline_support import (
    EVALUATION_VERSION,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    open_studio,
    wait_until,
)
from substitute_engine import DIAGNOSTIC, fake_png
from test_baseline_qualification import at_least, check

ATTEMPT = "/api/project/attempts"
SEEDS = (11, 22, 33)


def run_to_attempt(studio: TestClient, engine: SubstituteEngine, version: str) -> tuple[str, dict[str, Any]]:
    attempt_id = studio.post("/api/project/approvals", json={"version": version}).json()["attempt_id"]
    engine.await_launches(1)
    engine.release_render()
    wait_until(lambda: studio.get(f"{ATTEMPT}/{attempt_id}").json()["state"] == "complete", "the attempt to complete")
    body: dict[str, Any] = studio.get(f"{ATTEMPT}/{attempt_id}").json()
    return attempt_id, body


def verdicts_of(result: dict[str, Any], check_id: str) -> dict[str | None, str]:
    return {v["slot_id"]: v["verdict"] for v in result["verdicts"] if v["check_id"] == check_id}


def reasons_of(result: dict[str, Any]) -> list[tuple[str, str | None, str]]:
    return [(r["check_id"], r["slot_id"], r["cause"]) for r in result["qualification"]["reasons"]]


@pytest.mark.parametrize("how", ["entry says missing", "entry absent from the manifest"])
def test_a_missing_output_keeps_its_slot_in_place_and_never_renumbers_the_outputs_after_it(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    allow_outputs(3, monkeypatch)
    engine.report(outputs=[{}, {"status": "missing" if how == "entry says missing" else "absent"}, {}])
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5))))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, attempt = run_to_attempt(studio, engine, version)
        third = studio.get(attempt["result"]["slots"][2]["image"]["url"])

    slots = attempt["result"]["slots"]
    assert [(s["slot_id"], s["index"], s["status"]) for s in slots] == [
        ("output-1", 1, "scored"),
        ("output-2", 2, "missing"),
        ("output-3", 3, "scored"),
    ]
    assert slots[1] == {"slot_id": "output-2", "index": 2, "status": "missing"}
    assert slots[2]["image"] == {"kind": "available", "url": f"{ATTEMPT}/{attempt_id}/outputs/output-3/image"}
    assert third.content == fake_png(SEEDS[2])


def test_a_check_covering_a_missing_slot_is_unverified_never_failed_or_passed_and_the_reason_names_it(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch)
    # The engine reports an aggregate that holds, which must not stand in for the output it never produced.
    engine.report(outputs=[{}, {"status": "missing"}, {}], aggregates={"adherence": 0.5})
    version = baseline.commit(
        batch_config(
            check("floor", "aesthetic", at_least(0.5)),
            check("cap", "adherence", {"kind": "score", "direction": "at_most", "value": 0.9}, scope="aggregate"),
            check(
                "stretch",
                "adherence",
                {"kind": "score", "direction": "at_most", "value": 0.9},
                kind="optional",
                scope="aggregate",
            ),
        )
    )
    with open_studio(baseline.path, engine) as studio:
        _, attempt = run_to_attempt(studio, engine, version)

    result = attempt["result"]
    assert verdicts_of(result, "floor") == {"output-1": "passed", "output-2": "unverified", "output-3": "passed"}
    assert verdicts_of(result, "cap") == {None: "unverified"}
    assert verdicts_of(result, "stretch") == {None: "unverified"}
    assert result["qualification"]["qualifies"] is False
    assert reasons_of(result) == [("floor", "output-2", "missing_evidence"), ("cap", None, "missing_evidence")]


def test_every_failure_kind_and_a_low_score_are_distinct_and_an_evaluation_failure_with_an_image_keeps_it(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(5, monkeypatch)
    engine.report(
        outputs=[
            {"scores": {"aesthetic": 0.1}},
            {"status": "render_failed"},
            {"status": "evaluation_failed_with_image"},
            {"status": "evaluation_failed_without_image"},
            {},
        ]
    )
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22, 33, 44, 55)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, before = run_to_attempt(studio, engine, version)
        (launch,) = engine.invocations()
        shutil.rmtree(launch.run_dir)
        after = studio.get(f"{ATTEMPT}/{attempt_id}").json()
        kept = studio.get(after["result"]["slots"][2]["image"]["url"])

    slots = after["result"]["slots"]
    assert after == before
    assert [s["status"] for s in slots] == [
        "scored",
        "render_failed",
        "evaluation_failed_with_image",
        "evaluation_failed_without_image",
        "scored",
    ]
    assert slots[0]["scores"] == {"aesthetic": 0.1}
    assert slots[2] == {
        "slot_id": "output-3",
        "index": 3,
        "status": "evaluation_failed_with_image",
        "image": {"kind": "available", "url": f"{ATTEMPT}/{attempt_id}/outputs/output-3/image"},
    }
    assert slots[1] == {"slot_id": "output-2", "index": 2, "status": "render_failed"}
    assert slots[3] == {"slot_id": "output-4", "index": 4, "status": "evaluation_failed_without_image"}
    assert kept.content == fake_png(33)
    assert verdicts_of(after["result"], "floor") == {
        "output-1": "failed",
        "output-2": "unverified",
        "output-3": "unverified",
        "output-4": "unverified",
        "output-5": "passed",
    }
    assert reasons_of(after["result"]) == [
        ("floor", "output-1", "failed"),
        ("floor", "output-2", "missing_evidence"),
        ("floor", "output-3", "missing_evidence"),
        ("floor", "output-4", "missing_evidence"),
    ]


@pytest.mark.parametrize(
    "outputs",
    [
        pytest.param(None, id="the engine ends without writing a manifest"),
        pytest.param([{"status": "absent"}, {"status": "absent"}], id="the manifest lists no output"),
    ],
)
def test_a_run_that_ends_without_usable_outputs_shows_every_declared_slot_as_missing_and_does_not_qualify(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    outputs: list[dict[str, object]] | None,
) -> None:
    allow_outputs(2, monkeypatch)
    if outputs is None:
        engine.report(ending="failed")
    else:
        engine.report(outputs=outputs)
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        _, attempt = run_to_attempt(studio, engine, version)

    result = attempt["result"]
    assert attempt["state"] == "complete"
    assert attempt["progress"] is None
    assert result["slots"] == [
        {"slot_id": "output-1", "index": 1, "status": "missing"},
        {"slot_id": "output-2", "index": 2, "status": "missing"},
    ]
    assert result["evaluation_version"] == EVALUATION_VERSION
    assert verdicts_of(result, "floor") == {"output-1": "unverified", "output-2": "unverified"}
    assert result["qualification"]["qualifies"] is False
    assert reasons_of(result) == [("floor", "output-1", "missing_evidence"), ("floor", "output-2", "missing_evidence")]


def engine_text_anywhere_trellis_wrote(project: Path, attempt_id: str) -> list[str]:
    """Everything Trellis wrote for the attempt, outside the engine's own run directory."""
    root = project / ".git" / "trellis-studio" / "attempts" / attempt_id
    return [
        path.read_bytes().decode("latin-1")
        for path in root.rglob("*")
        if path.is_file() and path.relative_to(root).parts[0] != "run"
    ]


@pytest.mark.parametrize(
    "report",
    [
        pytest.param(
            {"outputs": [{"status": "render_failed"}, {"status": "evaluation_failed_with_image"}]}, id="failures"
        ),
        pytest.param(
            {"outputs": [{"status": "missing"}, {"status": "evaluation_failed_without_image"}]}, id="absences"
        ),
        pytest.param({"ending": "failed"}, id="the run ended"),
    ],
)
def test_the_engines_free_text_about_a_failure_reaches_no_response_record_or_log(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    report: dict[str, Any],
) -> None:
    allow_outputs(2, monkeypatch)
    engine.report(**report)
    caplog.set_level("DEBUG")
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id, attempt = run_to_attempt(studio, engine, version)
        responses = [json.dumps(attempt), studio.get(f"{ATTEMPT}/{attempt_id}").text]
        responses += [studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-{n}/image").text for n in (1, 2)]
        recorded = engine_text_anywhere_trellis_wrote(baseline.path, attempt_id)

    for text in [*responses, *recorded, caplog.text]:
        assert "ENGINE-FREE-TEXT" not in text
        assert "private-model" not in text
        assert "CUDA" not in text


def test_a_manifest_with_an_unknown_output_status_is_a_malformed_report_that_repeats_none_of_it(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allow_outputs(2, monkeypatch)
    engine.linger_after_finishing()  # the process stays alive, so the unreadable manifest is a failure and not a death
    engine.report(outputs=[{}, {"status": f"exploded: {DIAGNOSTIC}"}])
    caplog.set_level("DEBUG")
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = studio.post("/api/project/approvals", json={"version": version}).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        wait_until(lambda: (launch.run_dir / "manifest.json").exists(), "the engine's manifest")
        response = studio.get(f"{ATTEMPT}/{attempt_id}")
        recorded = engine_text_anywhere_trellis_wrote(baseline.path, attempt_id)
        engine.release_exit()

    assert response.status_code == 502
    assert response.json()["error"]["kind"] == "engine_report_malformed"
    for text in [response.text, *recorded, caplog.text]:
        assert "ENGINE-FREE-TEXT" not in text
        assert "exploded" not in text
        assert "CUDA" not in text
