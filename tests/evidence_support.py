"""Helpers for the evidence projection tests (slice #210): the wire contract of the agent's read operations, the values
planted in every operator- or engine-authored field, and a project that holds a result, Main revisions and forks.

The contract below is the design's and is independent of the studio's own models. Every operation answers a JSON object
and every free-form string in it is an identifier or one value of a closed vocabulary. A refusal is
`{"kind": "refused", "reason", "message"}` with `refused` true, where `message` is fixed words that echo nothing the
agent sent.

- `list_references` (no arguments) answers `{"references": [{"id", "media_type"}]}` in the order the references were
  attached. It has no filename, purpose or size.
- `read_proposal_version` is unchanged except that each entry of `run_config.bindings` is `{"reference_id", "slot"}`
  and has no `purpose`.
- `read_result` takes `{"attempt_id": str}` and answers, for one recorded attempt,

      {"kind": "result", "attempt_id", "state", "run_config_version", "explanation",
       "result": null | {"evidence", "qualifies", "outputs": [{"slot_id", "index", "status"}],
                         "verdicts": [{"check_id", "slot_id", "verdict", "score"}]}}

  `state` is `running`, `complete` or `interrupted`. `explanation` is the closed code of a failed run
  (`comfyui_unreachable`, `render_failed`, and the rest of the fixed vocabulary) or null. `result` is null while the
  attempt has none. `evidence` is `placeholder` or `unrecorded`. `status` is the slot status vocabulary. `verdict` is
  `passed`, `failed` or `unverified`, one row per check and slot (`slot_id` null for an aggregate check). `score` is the
  number the check's measure scored in that slot (or the aggregate) when the check is judged on a score and the result
  is not placeholder evidence, otherwise null. No axis name, detection element, evidence reference, label, engine
  message, host path or image appears. An id that names no attempt, or is not shaped like one, is refused with reason
  `not_found`, and arguments that do not validate with `invalid_input`.
- `list_main_revisions` (no arguments) answers `{"revisions": [{"number", "source_attempt", "run_config_version"}]}`
  oldest first, and `{"revisions": []}` while Main is empty.
- `list_forks` (no arguments) answers `{"forks": [...]}` in the order of the fork list route: a readable fork is
  `{"state": "ready", "fork_id", "origin_attempt_id", "run_config_version", "created_at"}` and a damaged one is
  `{"state": "damaged", "fork_id"}`. There is no title, status sentence, link or error text.
- A failure to read what a projection needs (an unreadable attempt record, an unreadable Main) is a refusal with reason
  `unavailable` in words, and the reply and the project carry on.
"""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from attempt_support import approve, await_complete
from baseline_support import (
    REFERENCE,
    SLOT,
    BaselineProject,
    SubstituteEngine,
    as_retained_before_evaluator_kinds,
    complete_run_config,
)
from fork_support import FORKS, edit_record, post_fork, state_dir
from main_support import plumb_revision
from substitute_engine import DIAGNOSTIC

PURPOSE = "PLANT-purpose-71d2"
FILENAME = "PLANT-filename-71d2.png"
FORK_TITLE = "PLANT-fork-title-71d2"
AXIS = "PLANT-axis-71d2"
ELEMENT = "PLANT-element-71d2"
EVIDENCE = "PLANT-evidence-71d2"
WIDGET_TEXT = "PLANT-widget-71d2"
LABEL = "PLANT-label-71d2"
RAW_RECORD = "PLANT-raw-record-71d2"

PLANTED = {
    "purpose": PURPOSE,
    "filename": FILENAME,
    "fork title": FORK_TITLE,
    "score axis": AXIS,
    "detection element": ELEMENT,
    "detection evidence": EVIDENCE,
    "widget text": WIDGET_TEXT,
    "revision label": LABEL,
    "engine message": DIAGNOSTIC,
}
"""Each operator- or engine-authored field the studio holds, with the value planted in it."""

WORKFLOW = json.dumps(
    {
        "nodes": [
            {"id": 1, "type": "LoadImage", "title": SLOT, "widgets_values": [WIDGET_TEXT]},
            {"id": 2, "type": "SaveImage"},
        ],
        "links": [],
    }
).encode()


def plant_reference(project: Path, *, purpose: str = PURPOSE, filename: str = FILENAME) -> None:
    """Rewrite the stored reference's metadata, as an operator's upload would have left it."""
    metadata = state_dir(project) / "references" / REFERENCE / "reference.json"
    stored = json.loads(metadata.read_text())
    stored["reference"]["purpose"] = purpose
    stored["reference"]["filename"] = filename
    metadata.write_text(json.dumps(stored))


def judged_attempt(
    studio: TestClient,
    baseline: BaselineProject,
    engine: SubstituteEngine,
    config: dict[str, object] | None = None,
    workflow: bytes | None = None,
) -> tuple[str, str]:
    """A version and its complete attempt, judged against the thresholds. Returns (version, attempt id)."""
    launched = engine.launch_count()
    version = baseline.commit(config, workflow) if workflow is not None else baseline.commit(config)
    attempt_id = str(approve(studio, version).json()["attempt_id"])
    engine.await_launches(launched + 1)
    engine.release_render()
    await_complete(studio, attempt_id)
    as_retained_before_evaluator_kinds(baseline.path, attempt_id)
    return version, attempt_id


def plant_result(baseline: BaselineProject, attempt_id: str) -> None:
    """Put an engine-authored score axis, detection element and evidence reference in the retained result."""

    def change(record: dict[str, Any]) -> None:
        output = record["result"]["outputs"][0]
        output["scores"][AXIS] = 0.25
        output["detections"] = [{"element": ELEMENT, "evidence": EVIDENCE}]

    edit_record(baseline, attempt_id, change)


def plant_revision_evidence(attempt_id: str) -> dict[str, object]:
    """Main's evidence for a result, whose check label and score axes are text the studio kept."""
    evidence: dict[str, object] = {
        "format": 1,
        "evaluation_version": "ev-1",
        "verdicts": [
            {
                "check_id": "aesthetic-floor",
                "label": LABEL,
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
                "scores": {AXIS: 0.9},
                "detections": [{"element": ELEMENT, "evidence": EVIDENCE}],
                "image": None,
            }
        ],
        "aggregates": None,
    }
    return evidence


def revisions_of(baseline: BaselineProject, version: str, attempt_id: str) -> None:
    """Two revisions on Main, written with plain Git as the documented layout says: one from this result."""
    plumb_revision(
        baseline.path, number=1, attempt_id=attempt_id, version=version, evidence=plant_revision_evidence(attempt_id)
    )
    plumb_revision(
        baseline.path, number=2, attempt_id="b" * 32, version=version, evidence=plant_revision_evidence("b" * 32)
    )


def retitled_fork(studio: TestClient, attempt_id: str, title: str = FORK_TITLE) -> str:
    fork_id = str(post_fork(studio, "request-0001", attempt_id).json()["fork_id"])
    assert studio.put(f"{FORKS}/{fork_id}/title", json={"title": title}).status_code == 200
    return fork_id


def config_planting(purpose: str = PURPOSE) -> dict[str, object]:
    """A complete run config whose binding carries the operator's purpose, as a stored version does."""
    return complete_run_config(bindings=[{"reference_id": REFERENCE, "purpose": purpose, "slot": SLOT}])
