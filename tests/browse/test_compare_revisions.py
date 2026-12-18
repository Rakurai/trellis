"""The selected experiment is compared with its measured parent or a chosen base.

Wire contract: `browse_compare_support`. Real routes and real Git on disposable targets; the expected edits are
stated here from the inputs each commit was written with, never read back through the reader. Nothing is launched
and nothing is written to the target.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_compare_support import (
    START_INPUTS,
    SURFACE,
    TEMPLATE,
    compare_target,
    comparison_url,
    record,
    template_text,
    tip,
)
from browse_history_support import begin_measured
from browse_support import RUNS, available_image, error_kind, experiment_url, open_listed
from conftest import git
from optimus_target_support import NEWER, OLDER, PRIMARY_METRIC, OptimusTarget, observable_state, png_for

BASE_MEASURES = {PRIMARY_METRIC: 0.4}


def _runs(client: TestClient, target: OptimusTarget) -> dict[str, dict[str, object]]:
    """The run threads, opening the target only once: a studio holds one project."""
    listed = client.get(RUNS)
    if listed.status_code == 200:
        return {run["branch"]: run for run in listed.json()["runs"]}
    return open_listed(client, target)


def _compare(
    client: TestClient, target: OptimusTarget, run: str, commit: str, base: str | None = None
) -> dict[str, object]:
    reply = client.get(comparison_url(_runs(client, target)[target.branch(run)], commit, base))
    assert reply.status_code == 200, reply.text
    body: dict[str, object] = reply.json()
    return body


def _two_scripted_runs(target: OptimusTarget) -> dict[str, str]:
    """The scripted histories: steps 20 → 21 → 26 on one run, 20 → 22 → 27 on the other, both numbering exp-001/002.
    Each record names the one before it as its measured parent, the first its run's baseline."""
    commits: dict[str, str] = {}
    commits["old0"] = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    commits["old1"] = record(
        target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, measured_parent=commits["old0"]
    )
    commits["old2"] = record(
        target, OLDER, 2, inputs={"steps": 26, "cfg": 7.0, "seed": 5}, measured_parent=commits["old1"]
    )
    commits["new0"] = begin_measured(target, NEWER, metrics=BASE_MEASURES)
    commits["new1"] = record(
        target, NEWER, 1, inputs={"steps": 22, "cfg": 7.0, "denoise": 1.0}, measured_parent=commits["new0"]
    )
    commits["new2"] = record(
        target, NEWER, 2, inputs={"steps": 27, "cfg": 7.0, "denoise": 1.0}, measured_parent=commits["new1"]
    )
    return commits


def test_each_run_shows_the_inputs_it_actually_changed_from_its_own_measured_parent(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    commits = _two_scripted_runs(target)

    older = _compare(client, target, OLDER, commits["old2"])
    newer = _compare(client, target, NEWER, commits["new2"])

    node = {"node": "3", "class_type": "KSampler"}
    assert older["edits"] == {
        "status": "available",
        "changes": [
            node | {"input": "denoise", "change": "removed", "before": 1.0, "after": None},
            node | {"input": "seed", "change": "added", "before": None, "after": 5},
            node | {"input": "steps", "change": "changed", "before": 21, "after": 26},
        ],
    }
    assert newer["edits"] == {
        "status": "available",
        "changes": [node | {"input": "steps", "change": "changed", "before": 22, "after": 27}],
    }
    assert older["base"] == {
        "status": "measured_parent",
        "run": {"id": _runs(client, target)[target.branch(OLDER)]["id"], "branch": target.branch(OLDER)},
        "commit": commits["old1"],
        "experiment": "exp-001",
        "kind": "experiment",
        "basis": "recorded",
    }
    assert newer["base"]["commit"] == commits["new1"]  # type: ignore[index]
    diff = older["diff"]["text"].splitlines()  # type: ignore[index]
    assert "-  steps: 21" in diff and "+  steps: 26" in diff and "-  denoise: 1.0" in diff and "+  seed: 5" in diff
    assert "27" not in "".join(diff)


def test_a_run_baseline_is_the_parent_of_its_first_experiment(client: TestClient, tmp_path: Path) -> None:
    target = compare_target(tmp_path / "target")
    commits = _two_scripted_runs(target)
    runs = _runs(client, target)

    body = _compare(client, target, OLDER, commits["old1"])

    assert body["base"] == {
        "status": "measured_parent",
        "run": {"id": runs[target.branch(OLDER)]["id"], "branch": target.branch(OLDER)},
        "commit": runs[target.branch(OLDER)]["baseline"]["commit"],  # type: ignore[index]
        "experiment": None,
        "kind": "baseline",
        "basis": "recorded",
    }
    assert [change["input"] for change in body["edits"]["changes"]] == ["steps"]  # type: ignore[index]


def test_a_record_that_left_the_tree_unchanged_gives_an_empty_summary_and_an_empty_diff(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    start = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    unchanged = record(target, OLDER, 1, measured_parent=start)

    body = _compare(client, target, OLDER, unchanged)

    assert body["edits"] == {"status": "available", "changes": []}
    assert body["diff"] == {"status": "available", "text": ""}
    assert body["base"]["kind"] == "baseline"  # type: ignore[index]


def test_a_recorded_measured_parent_names_the_base_even_when_a_later_record_exists(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    start = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    first = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, measured_parent=start)
    record(target, OLDER, 2, inputs={"steps": 24, "cfg": 7.0, "denoise": 1.0}, measured_parent=first)
    third = record(target, OLDER, 3, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0}, measured_parent=first)

    body = _compare(client, target, OLDER, third)

    assert body["base"]["commit"] == first and body["base"]["basis"] == "recorded"  # type: ignore[index]
    assert body["edits"]["changes"][0]["before"] == 21  # type: ignore[index]


def test_a_missing_base_a_missing_source_and_a_missing_image_are_each_explained_on_their_own(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    pathless = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, artifacts=False)
    start = begin_measured(target, NEWER, metrics=BASE_MEASURES)
    sourceless = record(target, NEWER, 1, files={SURFACE: None}, measured_parent=start)

    base_gone = _compare(client, target, OLDER, pathless)
    source_gone = _compare(client, target, NEWER, sourceless)
    image = client.get(experiment_url(_runs(client, target)[target.branch(OLDER)], pathless)).json()["image"]

    assert base_gone["edits"] == {"status": "unavailable", "reason": "base_missing"}
    assert image["status"] == "unavailable" and image["reason"] != "base_missing"
    assert source_gone["base"]["status"] == "measured_parent"  # type: ignore[index]
    assert source_gone["edits"] == {"status": "unavailable", "reason": "source_missing"}
    assert source_gone["diff"]["status"] == "available" and "-  steps: 20" in source_gone["diff"]["text"]  # type: ignore[index]
    kept = client.get(experiment_url(_runs(client, target)[target.branch(NEWER)], sourceless)).json()
    assert available_image(client, kept) == png_for(NEWER, 1)


@pytest.mark.parametrize(
    "files",
    [
        {SURFACE: "'3':\n  steps: !!python/object/apply:os.system ['touch EXECUTED']\n"},
        {SURFACE: "steps: 21\n'3':\n\tcfg: 7\n"},
        {SURFACE: "'3': [unclosed\n"},
        {TEMPLATE: "{not json"},
        {TEMPLATE: '["3"]'},
    ],
    ids=["python-tag", "tab-and-stray-key", "unclosed", "template-not-json", "template-not-an-object"],
)
def test_malformed_sources_are_isolated_without_executing_anything_or_hiding_the_rest(
    client: TestClient, tmp_path: Path, files: dict[str, str | None]
) -> None:
    target = compare_target(tmp_path / "target")
    start = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    broken = record(target, OLDER, 1, files=files, after=0.6, measured_parent=start)

    body = _compare(client, target, OLDER, broken)

    assert body["edits"] == {"status": "unavailable", "reason": "source_unreadable"}
    assert body["diff"]["status"] == "available"  # type: ignore[index]
    assert body["base"]["kind"] == "baseline"  # type: ignore[index]
    assert body["measures"][0]["selected"] == {"status": "measured", "value": 0.6}  # type: ignore[index]
    assert not list(tmp_path.rglob("EXECUTED")) and not list(Path.cwd().glob("EXECUTED"))


def test_a_template_input_change_is_a_change_of_that_node_and_input(client: TestClient, tmp_path: Path) -> None:
    target = compare_target(tmp_path / "target")
    start = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    inputs = START_INPUTS | {"cfg": 8.5}
    changed = record(target, OLDER, 1, files={TEMPLATE: template_text(inputs)}, measured_parent=start)

    body = _compare(client, target, OLDER, changed)

    assert body["edits"]["changes"] == [  # type: ignore[index]
        {"node": "3", "class_type": "KSampler", "input": "cfg", "change": "changed", "before": 7.0, "after": 8.5}
    ]


@pytest.mark.parametrize("base", ["f" * 40, "latest", "main"])
def test_an_unknown_base_is_refused_and_never_replaced_by_another_revision(
    client: TestClient, tmp_path: Path, base: str
) -> None:
    target = compare_target(tmp_path / "target")
    begin_measured(target, OLDER, metrics=BASE_MEASURES)
    selected = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    run = _runs(client, target)[target.branch(OLDER)]

    reply = client.get(comparison_url(run, selected, base))
    unrecorded = client.get(comparison_url(run, selected, git(target.path, "rev-parse", "main")))

    assert reply.status_code == 404 and error_kind(reply) == "base_not_found"
    assert unrecorded.status_code == 404 and error_kind(unrecorded) == "base_not_found"


def test_a_comparison_survives_the_run_advancing_and_a_later_record_changes_nothing_about_it(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    commits = _two_scripted_runs(target)
    before = client.get(comparison_url(_runs(client, target)[target.branch(OLDER)], commits["old1"]))

    record(target, OLDER, 3, inputs={"steps": 40, "cfg": 7.0, "denoise": 1.0})
    after = client.get(comparison_url(_runs(client, target)[target.branch(OLDER)], commits["old1"]))

    assert before.status_code == 200 and after.content == before.content
    assert tip(target, OLDER) != commits["old2"]


def test_browsing_comparisons_is_read_only(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    commits = _two_scripted_runs(target)
    _runs(client, target)
    state = observable_state(target.path)

    replies = [
        client.get(comparison_url(_runs(client, target)[target.branch(OLDER)], commits["old2"])),
        client.get(comparison_url(_runs(client, target)[target.branch(NEWER)], commits["new2"], base=commits["old1"])),
    ]

    assert [reply.status_code for reply in replies] == [200, 200]
    assert replies[1].json()["base"]["status"] == "selected"
    assert observable_state(target.path) == state
    paths = client.get("/openapi.json").json()["paths"]
    comparison = [methods for path, methods in paths.items() if path.endswith("/comparison")]
    assert len(comparison) == 1 and set(comparison[0]) == {"get"}


def test_an_abandoned_record_keeps_its_parents_tree_and_still_shows_its_own_image(
    client: TestClient, tmp_path: Path
) -> None:
    """Protection that holds before this slice, and proof the scripted histories carry the real source trees."""
    target = compare_target(tmp_path / "target")
    start = begin_measured(target, OLDER, metrics=BASE_MEASURES)
    success = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, measured_parent=start)
    abandoned = record(target, OLDER, 2, outcome="abandoned", after=None, measured_parent=success)
    run = _runs(client, target)[target.branch(OLDER)]

    listed = [(item["commit"], item["outcome"]) for item in run["experiments"]]  # type: ignore[attr-defined]
    detail = client.get(experiment_url(run, abandoned)).json()

    assert listed == [(success, "measured"), (abandoned, "abandoned")]
    assert "  steps: 21\n" in git(target.path, "show", f"{success}:{SURFACE}")
    trees = [git(target.path, "rev-parse", f"{commit}^{{tree}}") for commit in (abandoned, success)]
    assert trees[0] == trees[1]
    assert available_image(client, detail) == png_for(OLDER, 2)
