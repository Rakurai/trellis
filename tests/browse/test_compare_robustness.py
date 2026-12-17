"""A comparison survives hostile or oversized record content (slice #252, task #253 rework, R3 and R6).

Wire contract: `browse_compare_support`, with the two states added after independent review: a measure whose entry
is not a finite number is `unavailable` and keeps its name, and a raw diff over `MAX_DIFF_BYTES` is
`{"status": "unavailable", "reason": "diff_too_large"}`, never clipped and never empty. Real routes and real Git on
disposable targets; nothing is launched.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from browse_compare_support import (
    SURFACE,
    compare_target,
    comparison_url,
    measured_baseline,
    record,
)
from browse_support import RUNS, open_listed
from conftest import git
from optimus_target_support import OLDER, PRIMARY_METRIC, OptimusTarget
from trellis_studio import run_history
from trellis_studio.workflow_sources import MAX_SOURCE_BYTES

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
    [
        '{"huge": 1' + "0" * 400 + ', "ok": 0.0}',
        '{"huge": -1' + "0" * 400 + ', "ok": 0.0}',
        '{"huge": 1e999, "ok": 0.0}',
        '{"huge": NaN, "ok": 0.0}',
        '{"huge": -Infinity, "ok": 0.0}',
        '{"huge": true, "ok": 0.0}',
        '{"huge": false, "ok": 0.0}',
        '{"huge": "0.5", "ok": 0.0}',
        '{"huge": null, "ok": 0.0}',
        '{"huge": [1], "ok": 0.0}',
        '{"huge": {"a": 1}, "ok": 0.0}',
    ],
    ids=[
        "overflowing-integer",
        "negative-overflowing-integer",
        "infinite-float",
        "nan",
        "negative-infinity",
        "true",
        "false",
        "text",
        "null",
        "list",
        "object",
    ],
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


def test_an_oversized_integer_on_the_base_does_not_fail_the_comparison(client: TestClient, tmp_path: Path) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    first = record(target, OLDER, 1, inputs=STEPS, raw_block=_block('{"huge": 1' + "0" * 400 + ', "ok": 0.25}'))
    second = record(target, OLDER, 2, inputs={**STEPS, "steps": 22}, metrics_after={"ok": 0.75})

    measures = {m["name"]: m for m in _compare(client, target, second)["measures"]}

    assert measures["huge"] == {"name": "huge", "selected": UNAVAILABLE, "base": UNAVAILABLE}
    assert measures["ok"]["selected"] == {"status": "measured", "value": 0.75}
    assert measures["ok"]["base"] == {"status": "measured", "value": 0.25}
    assert first != second


@pytest.mark.parametrize(
    "raw",
    [
        '{"metrics_after": {"deep": ' + "[" * 100_000 + "]" * 100_000 + "}}",
        "[" * 100_000 + "]" * 100_000,
        '{"metrics_after": {"huge": 1' + "0" * 5_000 + "}}",
        '{"metrics_after": [1, 2]}',
        '{"metrics_after": 3}',
        '{"metrics_after": null}',
        "[1]",
        '"text"',
        "{not json",
    ],
    ids=[
        "deep-value",
        "deep-document",
        "huge-digit-run",
        "list-vector",
        "number-vector",
        "null-vector",
        "list",
        "text",
        "malformed",
    ],
)
def test_a_malformed_or_deep_vector_measures_nothing_but_the_primary_metric_and_fails_nothing(
    client: TestClient, tmp_path: Path, raw: str
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    commit = record(target, OLDER, 1, inputs=STEPS, raw_block=raw)

    body = _compare(client, target, commit)

    measures = {measure["name"]: measure for measure in body["measures"]}
    assert measures[PRIMARY_METRIC] == {
        "name": PRIMARY_METRIC,
        "selected": {"status": "measured", "value": 0.5},
        "base": {"status": "measured", "value": 0.4},
    }
    # Whether a deeply nested value is refused alone or with its block depends on the interpreter's stack; either
    # way no other name is measured.
    assert all(m["selected"] == UNAVAILABLE for name, m in measures.items() if name != PRIMARY_METRIC)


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


def test_the_limit_is_documented_and_an_ordinary_diff_is_far_below_it() -> None:
    assert run_history.MAX_DIFF_BYTES == 1_048_576
    assert run_history.MAX_DIFF_BYTES > 2 * MAX_SOURCE_BYTES


def test_a_diff_exactly_at_the_limit_is_shown_whole_and_one_byte_over_is_unavailable(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    commit = record(target, OLDER, 1, inputs=STEPS)
    shown = _compare(client, target, commit)["diff"]
    assert shown["status"] == "available"
    size = len(shown["text"].encode())
    assert size > 0

    monkeypatch.setattr(run_history, "MAX_DIFF_BYTES", size)
    at_limit = _compare(client, target, commit)["diff"]
    monkeypatch.setattr(run_history, "MAX_DIFF_BYTES", size - 1)
    over = _compare(client, target, commit)["diff"]

    assert at_limit == shown
    assert over == {"status": "unavailable", "reason": "diff_too_large"}


def test_bounded_git_output_stops_at_the_limit_and_returns_nothing_rather_than_a_clipped_prefix(
    tmp_path: Path,
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    commit = _large_document(target, 3)
    blob = f"{commit}:surfaces/notes.md"
    size = int(git(target.path, "cat-file", "-s", blob))

    assert run_history._git_bounded(target.path, size - 1, "cat-file", "blob", blob) is None  # pyright: ignore[reportPrivateUsage]
    whole = run_history._git_bounded(target.path, size, "cat-file", "blob", blob)  # pyright: ignore[reportPrivateUsage]
    assert whole is not None and len(whole) == size


def test_an_ordinary_diff_is_kept_when_the_structural_summary_is_unreadable(client: TestClient, tmp_path: Path) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    commit = record(target, OLDER, 1, files={SURFACE: "{not: [valid"})

    body = _compare(client, target, commit)

    assert body["edits"] == {"status": "unavailable", "reason": "source_unreadable"}
    assert body["diff"]["status"] == "available" and "not: [valid" in body["diff"]["text"]
    assert git(target.path, "rev-parse", commit) == commit
    assert json.dumps(body)
