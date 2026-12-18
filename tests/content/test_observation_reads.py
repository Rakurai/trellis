"""The agent reads what the engine observed of each output, and the evidence a Main revision committed, through the
SDK's own tool boundary and the studio's real stores. Synthetic engine records only; no real render, no model call.

An output's `detections` (element to `present`, `absent` or `not_judged`), `missing_evidence` and `metrics` appear
where the engine stated them and are left out where it did not, and `unreadable_evidence` names a record the engine
stated in a form Studio does not read.
"""

import base64
from typing import Any

from baseline_support import BaselineProject, SubstituteEngine, open_studio
from content_support import conversing, described, image_blocks, run_to_the_end
from evidence_support import plant_revision_evidence
from fake_agent import FakeAgent
from fork_support import edit_record
from main_support import plumb_revision
from substitute_engine import fake_png

OBSERVED = {"glasses": "present", "hat": "absent", "scarf": "not_judged"}
MISSING = [{"kind": "analyst_not_configured", "target": "scarf"}]
METRICS = {"sharpness": 0.25, "tiles": 4}
OPTIONAL = {"detections", "missing_evidence", "metrics", "unreadable_evidence"}


def judged(studio: Any, engine: SubstituteEngine, baseline: BaselineProject, output: dict[str, Any]) -> str:
    attempt_id = run_to_the_end(studio, engine, baseline, baseline.commit(), outputs=[output])
    return attempt_id


def test_an_output_the_engine_observed_as_absent_or_not_judged_is_read_as_recorded(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        plain = judged(studio, engine, baseline, {})
        stated = {"detections": OBSERVED, "missing_evidence": MISSING, "metrics": METRICS}
        observed = judged(studio, engine, baseline, stated)

        read = reply.call_through_sdk("read_result", {"attempt_id": observed})
        plain_read = reply.call_through_sdk("read_result", {"attempt_id": plain})

    assert read.is_error is False
    (output,) = described(read)["result"]["outputs"]
    assert output["detections"] == OBSERVED
    assert output["missing_evidence"] == MISSING
    assert output["metrics"] == {"sharpness": 0.25, "tiles": 4.0}
    assert output["image"]["state"] == "available" and output["scores"] == {"aesthetic": 0.8125}
    (plain_output,) = described(plain_read)["result"]["outputs"]
    assert OPTIONAL.isdisjoint(plain_output)


def test_a_record_the_engine_stated_in_a_form_not_read_is_named_and_costs_only_itself(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attempt_id = judged(studio, engine, baseline, {"detections": {"glasses": "maybe"}, "metrics": METRICS})
        edit_record(baseline, attempt_id, lambda record: record["result"].update(unreadable_evidence=["prose"]))

        result = reply.call("read_result", {"attempt_id": attempt_id}).content

    body: Any = result["result"]
    (output,) = body["outputs"]
    assert output["unreadable_evidence"] == ["detections"]
    assert "detections" not in output
    assert output["metrics"] == {"sharpness": 0.25, "tiles": 4.0}
    assert output["image"]["state"] == "available" and output["scores"] == {"aesthetic": 0.8125}
    assert body["unreadable_evidence"] == ["prose"]


def test_a_main_revision_reads_its_committed_image_through_the_identity_it_names(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attempt_id = judged(studio, engine, baseline, {})
        evidence = plant_revision_evidence(attempt_id)
        committed: Any = evidence["outputs"]
        committed[0]["image"] = {"attempt_id": attempt_id, "slot_id": "output-1", "sha256": "0" * 64}
        plumb_revision(baseline.path, number=1, attempt_id=attempt_id, version=baseline.commit(), evidence=evidence)

        revision: Any = reply.call("read_main_revision", {"number": 1}).content
        (named,) = revision["outputs"]
        named_image = named["image"]
        arguments = {"reference_id": None, "attempt_id": named_image["attempt_id"], "slot_id": named_image["slot_id"]}
        image = reply.call_through_sdk("read_image", arguments)

    assert named["image"] == {"state": "available", "attempt_id": attempt_id, "slot_id": "output-1"}
    (block,) = image_blocks(image)
    assert base64.b64decode(block.data) == fake_png(1234, 0)
