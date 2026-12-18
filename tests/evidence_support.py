"""Helpers for the evidence read tests (slices #210 and #276): the wire contract of the agent's read operations, the
values planted in every operator- or engine-authored field, and a project that holds a result, Main revisions and forks.

The contract below is the design's and is independent of the studio's own models. Every operation answers a JSON object.
A refusal is `{"kind": "refused", "reason", "message"}` with `refused` true, where `message` is fixed words that echo
nothing the agent sent.

- `list_references` (no arguments) answers `{"references": [{"id", "purpose", "filename", "media_type"}]}` in the order
  the references were attached.
- `read_result` takes `{"attempt_id": str}` and answers, for one recorded attempt,

      {"kind": "result", "attempt_id", "state", "run_config_version", "explanation", "explanation_text",
       "error_details": {"state": "not_recorded"}
                        | {"state": "recorded", "phase", "code", "message", "node_id", "prose"},
       "result": null | {"evidence", "qualifies", "aggregates", "checks",
                         "outputs": [{"slot_id", "index", "status", "scores", "detections", "checks", "image"}],
                         "verdicts": [{"check_id", "label", "kind", "scope", "measure", "threshold", "slot_id",
                                       "verdict", "score"}]}}

  `state` is `running`, `complete` or `interrupted`. `explanation` is the closed code of a failed run and
  `explanation_text` its words, both null otherwise. `error_details` is what the engine recorded of a failure or of
  unscored outputs, each field null where the record states none: the failure's `phase`, `code`, `message` and
  `node_id` and the manifest's `prose` object. `not_recorded` says the attempt kept none. `aggregates`, each output's
  `scores` (axis to number) and `detections` (`[{"element", "evidence"}]`) are what the attempt retained, null where it
  retained none. An output's `checks` is the engine's own per-output checks as the manifest recorded them,
  `[{"name", "status", "reason"}]` with `status` `passed`, `failed` or `unverified` and `reason` null where none was
  recorded (an unverified check may say why, as `analyst_not_configured`), `[]` where the engine recorded an empty list
  for the output and null where the output states no checks or is missing. The result's own `checks` is the manifest's
  aggregate map, each check name to `{"status", "passed", "failed", "unverified"}` with the last three the engine's
  counts, `{}` where it recorded none. Both are evidence apart from the Studio `verdicts` and change none of them.
  `image` is
  `{"state": "available", "attempt_id", "slot_id"}` when `read_image` can return the slot's retained image and
  `{"state": "unavailable"}` otherwise. A verdict row carries its check's recorded
  `label`, `kind`, `scope`, `measure` and `threshold` beside the `verdict` (`passed`, `failed` or `unverified`) and
  the `score` the check's measure scored when it is judged on a score and the result is not placeholder evidence. An
  id that names no attempt, or is not shaped like one, is refused with reason `not_found`, and arguments that do not
  validate with `invalid_input`.
- `list_main_revisions` (no arguments) answers `{"revisions": [{"number", "source_attempt", "run_config_version"}]}`
  oldest first, and `{"revisions": []}` while Main is empty.
- `read_main_revision` takes `{"number": int}` and answers `{"kind": "revision", "number", "source_attempt",
  "run_config_version", "evaluation_version", "verdicts": [{"check_id", "label", "kind", "scope", "slot_id",
  "verdict"}], "outputs": [{"slot_id", "index", "status", "scores", "detections", "image"}], "aggregates"}` from the
  revision's recorded evidence. A number with no revision is refused with `not_found`.
- `list_forks` (no arguments) answers `{"forks": [...]}` in the order of the fork list route: a readable fork is
  `{"state": "ready", "fork_id", "title", "origin_attempt_id", "run_config_version", "created_at"}` where `title` is the
  one the operator sees, and a damaged one is `{"state": "damaged", "fork_id"}`.
- A failure to read what an operation needs (an unreadable attempt record, an unreadable Main) is a refusal with reason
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
    "fork title": FORK_TITLE,
    "score axis": AXIS,
    "detection element": ELEMENT,
    "detection evidence": EVIDENCE,
    "widget text": WIDGET_TEXT,
    "revision label": LABEL,
    "engine message": DIAGNOSTIC,
}
"""Each field the studio holds, with the value planted in it, for the agent to read where it is recorded."""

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
        "aggregates": {AXIS: 0.9},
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
