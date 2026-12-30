"""Approved evaluation additions over a synthetic Loam project, with the service client replaced."""

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import pytest
from loam.client import Client, Refused
from loam.reader import Reader

from project_support import ADAPTER, AT, LATER, run_with_sample, write
from project_support import QUESTION as BASE
from trellis_studio.api import Evaluation
from trellis_studio.errors import InvalidAction
from trellis_studio.evaluations import Evaluations

QUESTION = {**BASE, "measurement": "width"}
NEW = {"id": "q2", "text": "Is it sharp?", "scope": "sample", "type": "boolean", "method": "judge"}
SAMPLE = [{"kind": "sample", "id": "s1"}]
PHOTO = {"location": "external", "path": "/inputs/photo.png"}
FULL = {"questions": [QUESTION, NEW], "summaries": []}


class Service:
    """Records the requests an approval sends and returns scripted IDs."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.refuse = False

    async def observe(self, project: str, request: dict[str, Any]) -> dict[str, str]:
        self.calls.append(("observe", request))
        return {"id": "o9"}

    async def execute(self, project: str, request: dict[str, Any]) -> dict[str, str]:
        self.calls.append(("execute", request))
        if self.refuse:
            raise Refused([{"field": "execution.count", "message": "Too many samples."}])
        return {"id": "r9"}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    write(tmp_path / "project.json", {"name": "synthetic", "adapter": "synthetic"})
    add_change(tmp_path, "c1")
    return tmp_path


def add_change(root: Path, change_id: str, parent: str | None = None) -> None:
    (root / "changes" / change_id).mkdir(parents=True, exist_ok=True)
    (root / "changes" / change_id / "workflow.json").write_text("{}", encoding="utf-8")
    write(
        root / "changes" / change_id / "change.json",
        {
            "id": change_id,
            "adapter": ADAPTER,
            "accepted_at": AT,
            "started_at": AT,
            "ended_at": AT,
            "outcome": "completed",
            "parent": parent,
            "artifact": f"changes/{change_id}/workflow.json",
            "submission": {"kind": "instruction", "execution": {"count": 1, "inputs": {"photo": PHOTO}}},
            "rubric": {"questions": [QUESTION]},
        },
    )


def add_observation(root: Path, observation: str, rubric: dict[str, Any], source_run: str | None = None) -> None:
    write(
        root / "observations" / f"{observation}.json",
        {
            "id": observation,
            "adapter": ADAPTER,
            "accepted_at": AT,
            "started_at": AT,
            "ended_at": LATER,
            "outcome": "completed",
            "source_run": source_run,
            "rubric": rubric,
            "subjects": SAMPLE,
        },
    )


def end_failed_run(root: Path, run: str) -> None:
    write(
        root / "changes" / "c1" / "runs" / run / "run.json",
        {
            "id": run,
            "adapter": ADAPTER,
            "accepted_at": AT,
            "started_at": AT,
            "ended_at": LATER,
            "outcome": "failed",
            "change": "c1",
            "origin": "execute",
            "requested": 1,
        },
    )


def view(root: Path, evaluations: Evaluations) -> dict[str, Any]:
    """The projected evaluation of c1, validated against the API schema."""
    reader = Reader(root, snapshot=True)
    views = evaluations.project(reader, reader.changes())
    return Evaluation.model_validate(views["c1"]).model_dump(mode="json")


def approve(evaluations: Evaluations, service: Service, **changes: Any) -> str:
    effective = view(evaluations.root, evaluations)["effective"]  # as the browser echoes it, plus one addition
    rubric = {"questions": [*effective["questions"], NEW], "summaries": effective["summaries"]}
    request = {"change": "c1", "rubric": rubric, "subjects": SAMPLE, "count": None} | changes
    return asyncio.run(evaluations.add(cast(Client, service), request, {"seconds": 5}))


def test_leaf_observes_only_the_additions_and_extends_the_effective_rubric(project: Path) -> None:
    run_with_sample(project, "c1")
    evaluations, service = Evaluations(project), Service()
    shown = view(project, evaluations)["subjects"]
    assert shown == [{"kind": "run", "id": "r1"}, *SAMPLE]

    assert approve(evaluations, service, subjects=shown) == "o9"

    additions = {"questions": [NEW], "summaries": []}
    assert service.calls == [("observe", {"subjects": SAMPLE, "rubric": additions, "limits": {"seconds": 5}})]
    add_observation(project, "o9", {"questions": [NEW]})
    add_observation(project, "o8", {"questions": [{**NEW, "id": "q3"}]})  # independent: never approved
    after = view(project, Evaluations(project))
    assert [q["id"] for q in after["effective"]["questions"]] == ["q1", "q2"]
    assert after["observations"] == ["o9"]


def test_child_anywhere_or_stale_request_refuses_without_calling_the_service(project: Path) -> None:
    run_with_sample(project, "c1")
    evaluations, service = Evaluations(project), Service()
    shown = view(project, evaluations)["subjects"]

    with pytest.raises(InvalidAction, match="retained samples"):
        approve(evaluations, service, subjects=SAMPLE)
    with pytest.raises(Refused) as counted:
        approve(evaluations, service, subjects=shown, count=2)
    assert counted.value.errors[0]["field"] == "count"
    with pytest.raises(Refused) as empty:
        approve(evaluations, service, subjects=shown, rubric=view(project, evaluations)["effective"])
    assert empty.value.errors[0]["field"] == "rubric"

    add_change(project, "c2", parent="c1")  # a child elsewhere, such as an exploration attempt
    assert "c2 continues" in view(project, evaluations)["blocked"]
    with pytest.raises(InvalidAction, match="c2 continues"):
        approve(evaluations, service, subjects=shown)
    assert service.calls == []


def test_first_execute_survives_refusal_and_adopts_only_its_own_observation(project: Path) -> None:
    evaluations, service = Evaluations(project), Service()
    service.refuse = True
    with pytest.raises(Refused):
        approve(evaluations, service, subjects=[], count=3)
    kept = view(project, evaluations)["pending"]
    assert (kept["count"], kept["run"], kept["rubric"]["questions"][1]["id"]) == (3, None, "q2")

    service.refuse = False
    assert approve(evaluations, service, subjects=[], count=2) == "r9"
    execution = service.calls[-1][1]["execution"]
    assert (execution["count"], execution["inputs"]) == (2, {"photo": PHOTO})
    assert [q["id"] for q in execution["scoring"]["questions"]] == ["q1", "q2"]
    assert view(project, evaluations)["pending"]["run"] == "r9"
    with pytest.raises(InvalidAction, match="no confirmed outcome"):
        approve(evaluations, service, subjects=[], count=2)

    add_observation(project, "o7", FULL)  # someone else's observation of the same subjects
    assert view(project, evaluations)["observations"] == []
    add_observation(project, "o6", FULL, source_run="r9")
    after = view(project, evaluations)
    assert after["observations"] == ["o6"] and after["pending"] is None


def test_first_run_that_ends_before_observation_reopens_the_retained_request(project: Path) -> None:
    evaluations, service = Evaluations(project), Service()
    approve(evaluations, service, subjects=[], count=2)
    end_failed_run(project, "r9")

    evaluations = Evaluations(project)
    reopened = view(project, evaluations)

    assert (reopened["pending"]["count"], reopened["pending"]["run"]) == (2, None)
    assert reopened["observations"] == []
    assert reopened["subjects"] == []
    assert approve(evaluations, service, subjects=[], count=4) == "r9"
    assert service.calls[-1][1]["execution"]["count"] == 4


def test_missing_approved_record_warns_and_is_left_out(project: Path) -> None:
    (project / ".trellis").mkdir()
    (project / ".trellis" / "evaluations.json").write_text(
        json.dumps({"changes": {"c1": {"observations": ["gone"]}}}), encoding="utf-8"
    )

    shown = view(project, Evaluations(project))

    assert "could not be read" in shown["warning"]
    assert [q["id"] for q in shown["effective"]["questions"]] == ["q1"]


def test_new_reduction_uses_existing_answers_without_commissioning_questions(project: Path) -> None:
    from trellis_studio.evidence import evidence

    run_with_sample(project, "c1")
    evaluations, service = Evaluations(project), Service()
    current = view(project, evaluations)
    rubric = current["effective"]
    rubric["summaries"] = [dict(id="q1", question="q1", operation="count")]
    approve(evaluations, service, subjects=current["subjects"], rubric=rubric)
    assert service.calls == []
    change = evidence(project, evaluations=Evaluations(project))[0]
    assert change["combined"][0]["summaries"][0]["definition"]["id"] == "q1"
