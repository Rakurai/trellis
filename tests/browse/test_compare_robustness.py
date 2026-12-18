"""A comparison survives an oversized diff.

Wire contract: `browse_compare_support`, with a diff over `MAX_DIFF_BYTES` reported as
`{"status": "unavailable", "reason": "diff_too_large"}`, never clipped and never empty. Real routes and real Git on
disposable targets; nothing is launched.
"""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from browse_compare_support import (
    compare_target,
    comparison_url,
    record,
)
from browse_history_support import begin_measured
from browse_support import RUNS, open_listed
from optimus_target_support import OLDER, PRIMARY_METRIC, OptimusTarget

BASE_MEASURES = {PRIMARY_METRIC: 0.4}
STEPS: dict[str, object] = {"steps": 21, "cfg": 7.0, "denoise": 1.0}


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


def _large_document(target: OptimusTarget, megabytes: int, parent: str) -> str:
    """A success that adds a document under `surfaces/` far larger than any one workflow source."""
    line = "# " + "x" * 78 + "\n"
    document = line * (megabytes * 1024 * 1024 // len(line))
    return record(target, OLDER, 1, inputs=STEPS, files={"surfaces/notes.md": document}, measured_parent=parent)


def test_a_diff_over_the_display_limit_is_unavailable_as_too_large_and_the_edit_summary_stays(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    start = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    commit = _large_document(target, 3, start)

    body = _compare(client, target, commit)

    assert body["diff"] == {"status": "unavailable", "reason": "diff_too_large"}
    assert body["edits"]["status"] == "available"
    assert body["edits"]["changes"] == [
        {"node": "3", "class_type": "KSampler", "input": "steps", "change": "changed", "before": 20, "after": 21}
    ]
    assert body["base"]["kind"] == "baseline"
