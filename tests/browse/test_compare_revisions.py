"""The selected experiment is compared with its measured parent or a chosen base (slice #252, S5.1 to S5.3, R3).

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
    measured_baseline,
    record,
    template_text,
    tip,
)
from browse_history_support import begin_unmeasured
from browse_support import RUNS, available_image, error_kind, experiment_url, open_listed
from conftest import git
from optimus_target_support import NEWER, OLDER, PRIMARY_METRIC, PRIVATE_NOTE, OptimusTarget, observable_state, png_for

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
    """The scripted histories: steps 20 → 21 → 26 on one run, 20 → 22 → 27 on the other, both numbering exp-001/002."""
    commits: dict[str, str] = {}
    measured_baseline(target, OLDER, BASE_MEASURES)
    commits["old1"] = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    commits["old2"] = record(target, OLDER, 2, inputs={"steps": 26, "cfg": 7.0, "seed": 5})
    measured_baseline(target, NEWER, BASE_MEASURES)
    commits["new1"] = record(target, NEWER, 1, inputs={"steps": 22, "cfg": 7.0, "denoise": 1.0})
    commits["new2"] = record(target, NEWER, 2, inputs={"steps": 27, "cfg": 7.0, "denoise": 1.0})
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
        "basis": "derived",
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
        "basis": "derived",
    }
    assert [change["input"] for change in body["edits"]["changes"]] == ["steps"]  # type: ignore[index]


def test_a_description_of_edits_that_left_the_tree_unchanged_gives_an_empty_summary_and_an_empty_diff(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    claimed = record(target, OLDER, 1, hypothesis="Raise the sampler steps from 20 to 40 and add a seed")

    body = _compare(client, target, OLDER, claimed)

    assert body["edits"] == {"status": "available", "changes": []}
    assert body["diff"] == {"status": "available", "text": ""}
    assert body["base"]["kind"] == "baseline"  # type: ignore[index]


def test_a_run_with_no_measured_parent_says_so_and_still_shows_the_selected_evidence_without_choosing_a_base(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    start = begin_unmeasured(target, OLDER)
    first = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, after=0.7)
    second = record(target, OLDER, 2, outcome="revise", after=None)

    body = _compare(client, target, OLDER, first)
    unmeasured = _compare(client, target, OLDER, second)

    assert body["base"] == {"status": "unavailable", "reason": "no_measured_parent"}
    assert body["edits"] == {"status": "unavailable", "reason": "base_missing"}
    assert body["diff"] == {"status": "unavailable", "reason": "base_missing"}
    assert body["measures"] == [
        {"name": PRIMARY_METRIC, "selected": {"status": "measured", "value": 0.7}, "base": {"status": "unavailable"}}
    ]
    # A later revise follows a success with no failed constraint, which is a measured parent (R3): the unmeasured
    # start never is, but the earlier success is, and the revise keeps its own unavailable measure.
    assert unmeasured["base"]["status"] == "measured_parent"  # type: ignore[index]
    assert unmeasured["base"]["commit"] == first and unmeasured["base"]["kind"] == "experiment"  # type: ignore[index]
    assert unmeasured["base"]["basis"] == "derived"  # type: ignore[index]
    assert unmeasured["base"]["commit"] != start  # type: ignore[index]
    assert unmeasured["measures"] == [
        {
            "name": PRIMARY_METRIC,
            "selected": {"status": "unavailable"},
            "base": {"status": "measured", "value": 0.7},
        }
    ]

    chosen = _compare(client, target, OLDER, first, base=start)

    assert chosen["base"]["status"] == "selected" and chosen["base"]["kind"] == "start"  # type: ignore[index]
    assert chosen["base"]["commit"] == start  # type: ignore[index]
    assert [change["input"] for change in chosen["edits"]["changes"]] == ["steps"]  # type: ignore[index]
    assert chosen["measures"][0]["base"] == {"status": "unavailable"}  # type: ignore[index]


def test_after_an_abandonment_the_base_is_the_latest_success_and_not_the_commit_just_before(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    success = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    abandoned = record(target, OLDER, 2, outcome="abandoned", after=None, measured_parent=[success])
    revised = record(target, OLDER, 3, outcome="revise", after=None)
    later = record(target, OLDER, 4, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0})

    after = _compare(client, target, OLDER, later)
    marker = _compare(client, target, OLDER, abandoned)

    assert after["base"]["commit"] not in {abandoned, revised}  # type: ignore[index]
    assert after["base"]["commit"] == success  # type: ignore[index]
    assert after["edits"]["changes"] == [  # type: ignore[index]
        {"node": "3", "class_type": "KSampler", "input": "steps", "change": "changed", "before": 21, "after": 26}
    ]
    assert marker["base"]["commit"] == success and marker["base"]["basis"] == "recorded"  # type: ignore[index]
    assert marker["edits"] == {"status": "available", "changes": []}


def test_a_recorded_measured_parent_names_the_base_even_when_a_later_success_exists(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    first = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    record(target, OLDER, 2, inputs={"steps": 24, "cfg": 7.0, "denoise": 1.0})
    third = record(target, OLDER, 3, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0}, measured_parent=[first])

    body = _compare(client, target, OLDER, third)

    assert body["base"]["commit"] == first and body["base"]["basis"] == "recorded"  # type: ignore[index]
    assert body["edits"]["changes"][0]["before"] == 21  # type: ignore[index]


@pytest.mark.parametrize("trailers", ["unknown", "other_run", "two_distinct"])
def test_an_unresolvable_or_ambiguous_parent_trailer_claims_no_automatic_base(
    client: TestClient, tmp_path: Path, trailers: str
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    first = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    measured_baseline(target, NEWER, BASE_MEASURES)
    elsewhere = record(target, NEWER, 1, inputs={"steps": 22, "cfg": 7.0, "denoise": 1.0})
    named = {"unknown": ["f" * 40], "other_run": [elsewhere], "two_distinct": [first, "e" * 40]}[trailers]
    second = record(target, OLDER, 2, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0}, measured_parent=named)

    body = _compare(client, target, OLDER, second)

    assert body["base"] == {"status": "unavailable", "reason": "unresolved_parent"}
    assert body["edits"] == {"status": "unavailable", "reason": "base_missing"}
    assert body["measures"][0]["selected"]["status"] == "measured"  # type: ignore[index]


def test_failed_and_unverified_constraints_are_reported_and_a_later_record_skips_them_as_the_automatic_base(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    clean = record(
        target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, constraints=[("latency", "passed")]
    )
    infeasible = record(
        target,
        OLDER,
        2,
        inputs={"steps": 24, "cfg": 7.0, "denoise": 1.0},
        constraints=[("latency", "failed"), ("memory", "passed"), ("style", "maybe")],
        evidence="review-note-7",
    )
    later = record(target, OLDER, 3, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0})

    skipped = _compare(client, target, OLDER, later)
    reported = _compare(client, target, OLDER, infeasible)
    chosen = _compare(client, target, OLDER, later, base=infeasible)

    assert skipped["base"]["commit"] == clean  # type: ignore[index]
    assert skipped["checks"] == []
    assert reported["checks"] == [
        {"name": "latency", "status": "failed"},
        {"name": "memory", "status": "passed"},
        {"name": "style", "status": "unverified"},
    ]
    assert reported["evidence_ref"] == "review-note-7"
    assert chosen["base"]["status"] == "selected" and chosen["base"]["commit"] == infeasible  # type: ignore[index]
    assert chosen["edits"]["changes"][0]["before"] == 24  # type: ignore[index]


def test_without_any_constraint_the_latest_preceding_success_is_the_parent(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    second = record(target, OLDER, 2, inputs={"steps": 24, "cfg": 7.0, "denoise": 1.0})
    third = record(target, OLDER, 3, inputs={"steps": 26, "cfg": 7.0, "denoise": 1.0})

    assert _compare(client, target, OLDER, third)["base"]["commit"] == second  # type: ignore[index]


def test_measures_come_from_each_records_own_vector_and_keep_a_recorded_zero(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, {PRIMARY_METRIC: 0.4, "sharpness": 0.2})
    selected = record(
        target,
        OLDER,
        1,
        inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0},
        after=0.0,
        metrics_before={PRIMARY_METRIC: 0.9},
        metrics_after={PRIMARY_METRIC: 0.0, "detail": 0.3},
    )

    body = _compare(client, target, OLDER, selected)

    assert body["measures"] == [
        {"name": "detail", "selected": {"status": "measured", "value": 0.3}, "base": {"status": "unavailable"}},
        {"name": "sharpness", "selected": {"status": "unavailable"}, "base": {"status": "measured", "value": 0.2}},
        {
            "name": PRIMARY_METRIC,
            "selected": {"status": "measured", "value": 0.0},
            "base": {"status": "measured", "value": 0.4},
        },
    ]


def test_a_record_without_a_metrics_block_keeps_its_primary_name_when_the_value_is_unavailable(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    unvalued = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, after=None, fenced=False)
    valued = record(target, OLDER, 2, outcome="revise", after=0.5, fenced=False)

    assert _compare(client, target, OLDER, unvalued)["measures"] == [
        {"name": PRIMARY_METRIC, "selected": {"status": "unavailable"}, "base": {"status": "measured", "value": 0.4}}
    ]
    assert _compare(client, target, OLDER, valued)["measures"][0]["selected"] == {"status": "measured", "value": 0.5}  # type: ignore[index]


def test_a_missing_base_a_missing_source_and_a_missing_image_are_each_explained_on_their_own(
    client: TestClient, tmp_path: Path
) -> None:
    target = compare_target(tmp_path / "target")
    begin_unmeasured(target, OLDER)
    pathless = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0}, artifacts=False)
    measured_baseline(target, NEWER, BASE_MEASURES)
    sourceless = record(target, NEWER, 1, files={SURFACE: None})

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
    measured_baseline(target, OLDER, BASE_MEASURES)
    broken = record(target, OLDER, 1, files=files, after=0.6, metrics_after={PRIMARY_METRIC: 0.6})

    body = _compare(client, target, OLDER, broken)

    assert body["edits"] == {"status": "unavailable", "reason": "source_unreadable"}
    assert body["diff"]["status"] == "available"  # type: ignore[index]
    assert body["base"]["kind"] == "baseline"  # type: ignore[index]
    assert body["measures"][0]["selected"] == {"status": "measured", "value": 0.6}  # type: ignore[index]
    assert not list(tmp_path.rglob("EXECUTED")) and not list(Path.cwd().glob("EXECUTED"))


def test_a_template_input_change_is_a_change_of_that_node_and_input(client: TestClient, tmp_path: Path) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    inputs = START_INPUTS | {"cfg": 8.5}
    changed = record(target, OLDER, 1, files={TEMPLATE: template_text(inputs)})

    body = _compare(client, target, OLDER, changed)

    assert body["edits"]["changes"] == [  # type: ignore[index]
        {"node": "3", "class_type": "KSampler", "input": "cfg", "change": "changed", "before": 7.0, "after": 8.5}
    ]


@pytest.mark.parametrize("base", ["f" * 40, "latest", "main"])
def test_an_unknown_base_is_refused_and_never_replaced_by_another_revision(
    client: TestClient, tmp_path: Path, base: str
) -> None:
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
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


def test_browsing_comparisons_is_read_only_and_never_exposes_the_authors_text(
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
    assert all(PRIVATE_NOTE not in reply.text for reply in replies)
    paths = client.get("/openapi.json").json()["paths"]
    comparison = [methods for path, methods in paths.items() if path.endswith("/comparison")]
    assert len(comparison) == 1 and set(comparison[0]) == {"get"}


def test_several_distinct_constraints_on_a_record_do_not_hide_its_image_or_its_listing(
    client: TestClient, tmp_path: Path
) -> None:
    """Protection that holds before this slice: constraint trailers are never an identity conflict."""
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    constrained = record(
        target,
        OLDER,
        1,
        inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0},
        constraints=[("latency", "failed"), ("memory", "passed"), ("style", "unverified")],
    )
    run = _runs(client, target)[target.branch(OLDER)]

    detail = client.get(experiment_url(run, constrained)).json()

    assert [item["commit"] for item in run["experiments"]] == [constrained]  # type: ignore[attr-defined]
    assert available_image(client, detail) == png_for(OLDER, 1)


def test_records_with_real_sources_and_a_measured_parent_trailer_still_list_and_show_their_own_images(
    client: TestClient, tmp_path: Path
) -> None:
    """Protection that holds before this slice, and proof the scripted histories carry the real source trees."""
    target = compare_target(tmp_path / "target")
    measured_baseline(target, OLDER, BASE_MEASURES)
    success = record(target, OLDER, 1, inputs={"steps": 21, "cfg": 7.0, "denoise": 1.0})
    abandoned = record(target, OLDER, 2, outcome="abandoned", after=None, measured_parent=[success])
    run = _runs(client, target)[target.branch(OLDER)]

    listed = [(item["commit"], item["outcome"]) for item in run["experiments"]]  # type: ignore[attr-defined]
    detail = client.get(experiment_url(run, abandoned)).json()

    assert listed == [(success, "success"), (abandoned, "abandoned")]
    assert "  steps: 21\n" in git(target.path, "show", f"{success}:{SURFACE}")
    trees = [git(target.path, "rev-parse", f"{commit}^{{tree}}") for commit in (abandoned, success)]
    assert trees[0] == trees[1]
    assert available_image(client, detail) == png_for(OLDER, 2)
