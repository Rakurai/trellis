"""A comparison survives non-numeric measures and an oversized diff.

Wire contract: `browse_compare_support`, with the two states added after independent review: a measure whose entry
is not a finite number is `unavailable` and keeps its name, and a raw diff over `MAX_DIFF_BYTES` is
`{"status": "unavailable", "reason": "diff_too_large"}`, never clipped and never empty. Real routes and real Git on
disposable targets; nothing is launched.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from browse_compare_support import (
    compare_target,
    comparison_url,
    measured_baseline,
    record,
)
from browse_support import RUNS, open_listed
from optimus_target_support import OLDER, PRIMARY_METRIC, OptimusTarget

BASE_MEASURES = {PRIMARY_METRIC: 0.4}
STEPS: dict[str, object] = {"steps": 21, "cfg": 7.0, "denoise": 1.0}
UNAVAILABLE = {"status": "unavailable"}


def _compare(client: TestClient, target: OptimusTarget, commit: str) -> dict[str, Any]:
    listed = client.get(RUNS)
    if listed.status_code == 200:
        runs = {run["branch"]: run for run in listed.json()["runs"]}
    else:
        runs = open_listed(client, target)
    reply = client.get(comparison_url(runs[target.branch(OLDER)], commit))
    assert reply.status_code == 200, reply.text
    body: dict[str, Any] = reply.json()
    return body


def _selected(body: dict[str, Any]) -> dict[str, Any]:
    return {measure["name"]: measure["selected"] for measure in body["measures"]}


def _block(after: str) -> str:
    return '{"metrics_before": {}, "metrics_after": ' + after + "}"


@pytest.mark.parametrize(
    "after",
    ['{"huge": 1' + "0" * 400 + ', "ok": 0.0}', '{"huge": NaN, "ok": 0.0}', '{"huge": "0.5", "ok": 0.0}'],
    ids=["overflowing-integer", "nan", "text"],
)
def test_an_invalid_entry_is_unavailable_and_keeps_its_name_and_its_valid_neighbours(
    client: TestClient, tmp_path: Path, after: str
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    commit = record(target, OLDER, 1, inputs=STEPS, raw_block=_block(after))

    selected = _selected(_compare(client, target, commit))

    assert selected["huge"] == UNAVAILABLE
    assert selected["ok"] == {"status": "measured", "value": 0.0}
    assert selected[PRIMARY_METRIC] == {"status": "measured", "value": 0.5}


def test_a_zero_and_negative_values_stay_measured_beside_invalid_ones(client: TestClient, tmp_path: Path) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    raw = _block('{"flag": true, "zero": 0, "neg": -2.5, "int": 3}')
    commit = record(target, OLDER, 1, inputs=STEPS, raw_block=raw)

    selected = _selected(_compare(client, target, commit))

    assert selected["flag"] == UNAVAILABLE
    assert selected["zero"] == {"status": "measured", "value": 0.0}
    assert selected["neg"] == {"status": "measured", "value": -2.5}
    assert selected["int"] == {"status": "measured", "value": 3.0}


def _large_document(target: OptimusTarget, megabytes: int) -> str:
    """A success that adds a document under `surfaces/` far larger than any one workflow source."""
    line = "# " + "x" * 78 + "\n"
    document = line * (megabytes * 1024 * 1024 // len(line))
    return record(target, OLDER, 1, inputs=STEPS, files={"surfaces/notes.md": document})


def test_a_diff_over_the_display_limit_is_unavailable_as_too_large_and_the_edit_summary_stays(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    commit = _large_document(target, 3)

    body = _compare(client, target, commit)

    assert body["diff"] == {"status": "unavailable", "reason": "diff_too_large"}
    assert body["edits"]["status"] == "available"
    assert body["edits"]["changes"] == [
        {"node": "3", "class_type": "KSampler", "input": "steps", "change": "changed", "before": 20, "after": 21}
    ]
    assert body["base"]["kind"] == "baseline"

