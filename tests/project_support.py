"""Synthetic project records for route and projection tests."""

import json
from pathlib import Path
from typing import Any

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
