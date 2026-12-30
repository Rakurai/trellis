"""Evidence projection over a synthetic Loam project written to a temporary directory."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.evidence import evidence

AT = "2026-01-01T00:00:00+00:00"
LATER = "2026-01-01T00:05:00+00:00"
ADAPTER = {"name": "synthetic", "revision": "1"}
QUESTION = {"id": "q1", "text": "Width", "scope": "sample", "type": "integer", "method": "measure"}
SEED = 12345678901234567890  # beyond what a JSON number keeps exact in the browser


def write(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")


def change(root: Path, change_id: str) -> None:
    write(
        root / "changes" / change_id / "change.json",
        {
            "id": change_id,
            "adapter": ADAPTER,
            "accepted_at": AT,
            "started_at": AT,
            "ended_at": AT,
            "outcome": "completed",
            "submission": {"kind": "instruction"},
            "rubric": {"questions": [QUESTION]},
        },
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    write(tmp_path / "project.json", {"name": "synthetic", "adapter": "synthetic"})
    return tmp_path


def run_with_sample(root: Path, change_id: str) -> None:
    write(
        root / "changes" / change_id / "runs" / "r1" / "run.json",
        {
            "id": "r1",
            "adapter": ADAPTER,
            "accepted_at": AT,
            "started_at": AT,
            "ended_at": AT,
            "outcome": "completed",
            "change": change_id,
            "origin": "construction",
            "requested": 1,
            "samples": [
                {
                    "id": "s1",
                    "number": 1,
                    "outcome": "completed",
                    "submitted": {"3": {"inputs": {"seed": SEED, "steps": 20}}},
                }
            ],
        },
    )


def observe(root: Path, answers: list[dict[str, Any]]) -> None:
    write(
        root / "observations" / "o1.json",
        {
            "id": "o1",
            "adapter": ADAPTER,
            "accepted_at": AT,
            "started_at": AT,
            "ended_at": LATER,
            "outcome": "completed",
            "rubric": {"questions": [QUESTION]},
            "subjects": [{"kind": "sample", "id": "s1"}],
            "answers": answers,
        },
    )


def test_corrupt_record_is_reported_while_healthy_changes_still_show(project: Path) -> None:
    change(project, "c1")
    corrupt = project / "changes" / "c2" / "change.json"
    corrupt.parent.mkdir(parents=True)
    corrupt.write_text("{not json", encoding="utf-8")
    errors: list[str] = []

    shown = evidence(project, errors)

    assert [item["id"] for item in shown] == ["c1"]
    assert any("changes/c2/change.json" in message for message in errors)


def test_later_unavailable_retry_stays_visible_beside_the_latest_value(project: Path) -> None:
    change(project, "c1")
    run_with_sample(project, "c1")
    subject = {"kind": "sample", "id": "s1"}
    observe(
        project,
        [
            {"id": "a1", "subject": subject, "question": "q1", "at": AT, "value": 512},
            {"id": "a2", "subject": subject, "question": "q1", "at": LATER, "unavailable": "judge timed out"},
        ],
    )

    [shown] = evidence(project)

    [entry] = shown["combined"]
    [row] = entry["subjects"]
    assert row["state"] == "value"
    assert row["answer"]["value"] == 512
    assert [retry["unavailable"] for retry in row["newer_unavailable"]] == ["judge timed out"]
    assert entry["coverage"] == {"total": 1, "available": 1, "missing": 0}


def test_unanswered_subject_is_not_reported_as_a_value(project: Path) -> None:
    change(project, "c1")
    run_with_sample(project, "c1")

    [shown] = evidence(project)

    [row] = shown["combined"][0]["subjects"]
    assert row["state"] == "unanswered"
    assert row["answer"] is None


def test_submitted_graph_is_replaced_by_exact_seed_text(project: Path) -> None:
    change(project, "c1")
    run_with_sample(project, "c1")

    [shown] = evidence(project)

    [sample] = shown["runs"][0]["samples"]
    assert "submitted" not in sample
    assert sample["submitted_seeds"] == {"3.inputs.seed": str(SEED)}
    assert "artifact_text" not in shown


def test_each_record_file_is_read_once_however_many_changes_exist(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for change_id in ("c1", "c2", "c3"):
        change(project, change_id)
        run_with_sample(project, change_id)
    observe(project, [])
    reads: Counter[str] = Counter()
    original = Path.read_text

    def counting(self: Path, *args: Any, **kwargs: Any) -> str:
        reads[str(self)] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting)

    assert len(evidence(project)) == 3

    records = {path: count for path, count in reads.items() if path.endswith(".json")}
    assert records and max(records.values()) == 1


def test_comparison_matches_renamed_measurements_but_separates_other_reductions(project: Path) -> None:
    for name, op in [("old", "median"), ("new", "median"), ("other", "range")]:
        change(project, name)
        path = project / "changes" / name / "change.json"
        record = json.loads(path.read_text())
        record["rubric"] = {
            "questions": [dict(QUESTION, id=name, text=name, measurement="width")],
            "summaries": [dict(id=name, question=name, operation=op)],
        }
        write(path, record)

    keys = {item["id"]: item["combined"][0]["summaries"][0]["comparison"] for item in evidence(project)}
    assert keys["old"] == keys["new"] != keys["other"]
