"""The attempt view's recorded evidence and the image preview's integrity (slice #276, task #278), through real routes
with the substitute engine as a separate process.

Wire contract (Pydantic owns it). A slot has a `checks` key, `[{name, status, reason}]`, only when the engine recorded
at least one check for it; a result's `checks` maps each check name to `{status, passed, failed, unverified}` and is
`{}` when the engine recorded none. Both sit beside the verdicts and never change them. An image URL answers the
retained bytes only while they are the bytes retained for that slot: the record's digest decides where it kept one.
"""

import hashlib
import json
import logging
from typing import Any

import pytest

from attempt_support import ATTEMPT, record_of
from baseline_support import BaselineProject, SubstituteEngine, open_studio
from content_support import run_to_the_end
from fork_support import edit_record, snapshot
from substitute_engine import DIAGNOSTIC

RECORDED = {
    "engine-sharp": False,
    "engine-framing": True,
    "engine-tone": {"status": "unverified", "reason": "analyst_not_configured"},
}


def test_a_slots_recorded_checks_and_the_runs_counts_are_in_the_view_beside_unchanged_verdicts(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        plain = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{}])
        checked = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{"checks": RECORDED}])
        shown = studio.get(f"{ATTEMPT}/{checked}").json()["result"]
        unchecked = studio.get(f"{ATTEMPT}/{plain}").json()["result"]

    assert shown["slots"][0]["checks"] == [
        {"name": "engine-sharp", "status": "failed", "reason": None},
        {"name": "engine-framing", "status": "passed", "reason": None},
        {"name": "engine-tone", "status": "unverified", "reason": "analyst_not_configured"},
    ]
    assert shown["checks"]["engine-tone"] == {"status": "unverified", "passed": 0, "failed": 0, "unverified": 1}
    assert shown["checks"]["engine-sharp"] == {"status": "failed", "passed": 0, "failed": 1, "unverified": 0}
    assert "checks" not in unchecked["slots"][0] and unchecked["checks"] == {}
    assert shown["verdicts"] == unchecked["verdicts"] and shown["qualification"] == unchecked["qualification"]


def test_the_view_of_an_attempt_that_kept_no_details_or_checks_reopens_unchanged_and_the_record_is_not_rewritten(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    def as_written_before(record: dict[str, Any]) -> None:
        for key in ("checks", "error_details"):
            record["result"].pop(key, None)
        for output in record["result"]["outputs"]:
            for key in ("checks", "sha256"):
                output.pop(key, None)

    with open_studio(baseline.path, engine) as studio:
        attempt_id = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{"checks": RECORDED}])
        edit_record(baseline, attempt_id, as_written_before)
        before = snapshot(record_of(baseline, attempt_id).parent)

        shown = studio.get(f"{ATTEMPT}/{attempt_id}").json()
        image = studio.get(shown["result"]["slots"][0]["image"]["url"])

        after = snapshot(record_of(baseline, attempt_id).parent)

    assert shown["error_details"] == {"state": "not_recorded"}
    assert shown["result"]["checks"] == {} and "checks" not in shown["result"]["slots"][0]
    assert shown["result"]["slots"][0]["image"]["kind"] == "available" and image.content.startswith(b"\x89PNG")
    assert after == before


def test_a_newly_retained_image_keeps_its_digest_and_is_served_only_while_it_matches(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        attempt_id = run_to_the_end(studio, engine, baseline, baseline.commit())
        record = record_of(baseline, attempt_id)
        file = record.parent / "outputs" / "output-1.png"
        original = file.read_bytes()
        digest = json.loads(record.read_text())["result"]["outputs"][0]["sha256"]
        url = f"{ATTEMPT}/{attempt_id}/outputs/output-1/image"

        served = studio.get(url)
        file.write_bytes(original[:-1] + bytes([original[-1] ^ 0xFF]))
        changed = studio.get(url)
        shown = studio.get(f"{ATTEMPT}/{attempt_id}").json()["result"]["slots"][0]["image"]

    assert digest == hashlib.sha256(original).hexdigest()
    assert served.status_code == 200 and served.content == original
    assert changed.status_code == 404 and shown == {"kind": "unavailable"}


def test_a_slot_linked_to_a_file_outside_its_attempt_is_not_served_and_its_target_is_not_read(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Any
) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"\x89PNG\r\n\x1a\nOUTSIDE-3c7a")
    with open_studio(baseline.path, engine) as studio:
        attempt_id = run_to_the_end(studio, engine, baseline, baseline.commit())
        file = record_of(baseline, attempt_id).parent / "outputs" / "output-1.png"
        file.unlink()
        file.symlink_to(outside)

        linked = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/image")

    assert linked.status_code == 404 and b"OUTSIDE-3c7a" not in linked.content


def test_the_engines_recorded_text_stays_out_of_the_log_while_the_view_carries_it(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with open_studio(baseline.path, engine) as studio:
        attempt_id = run_to_the_end(
            studio, engine, baseline, baseline.commit(), outputs=[{"status": "render_failed", "checks": RECORDED}]
        )
        shown = studio.get(f"{ATTEMPT}/{attempt_id}").json()

    assert shown["error_details"]["prose"] == {"failure": DIAGNOSTIC}
    assert shown["result"]["slots"][0]["checks"][2]["reason"] == "analyst_not_configured"
    assert DIAGNOSTIC not in caplog.text and "analyst_not_configured" not in caplog.text


def test_a_failed_unjudged_slot_states_what_the_engine_observed_beside_unchanged_verdicts(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    observed = {
        "status": "evaluator_failed_with_image",
        "detections": {"glasses": "not_judged", "hat": "absent"},
        "missing_evidence": [{"kind": "analyst_not_configured", "target": "glasses"}],
        "metrics": {"sharpness": 0.25},
    }
    with open_studio(baseline.path, engine) as studio:
        plain = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[{"status": observed["status"]}])
        stated = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[observed])
        shown = studio.get(f"{ATTEMPT}/{stated}").json()["result"]
        unobserved = studio.get(f"{ATTEMPT}/{plain}").json()["result"]

    slot = shown["slots"][0]
    assert slot["recorded_detections"] == {"glasses": "not_judged", "hat": "absent"}
    assert slot["missing_evidence"] == [{"kind": "analyst_not_configured", "target": "glasses"}]
    assert slot["metrics"] == {"sharpness": 0.25} and "unreadable_evidence" not in slot
    assert slot["image"]["kind"] == "available"
    assert "recorded_detections" not in unobserved["slots"][0]
    assert shown["verdicts"] == unobserved["verdicts"] and shown["qualification"] == unobserved["qualification"]


def test_a_record_the_engine_stated_in_an_unknown_form_is_named_on_the_slot_and_the_image_stays(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        attempt_id = run_to_the_end(
            studio, engine, baseline, baseline.commit(), outputs=[{"detections": ["glasses"], "metrics": {"a": 1}}]
        )
        shown = studio.get(f"{ATTEMPT}/{attempt_id}").json()["result"]

    slot = shown["slots"][0]
    assert slot["unreadable_evidence"] == ["detections"] and "recorded_detections" not in slot
    assert slot["metrics"] == {"a": 1.0} and slot["image"]["kind"] == "available"
