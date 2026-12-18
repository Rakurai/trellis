"""An operator opening a project or clone sees the recorded runs and compares an experiment with its actual parent.

The facts come from the installed Optimus read commands (`clo runs`, `clo history`, `clo show`), here the stand-in
`tests/fake_clo.py` serving the examples of `tests/engine_shapes/clo.*.json` for the repository `recorded_support`
builds. Real routes and real Git. The scenario is in `recorded_support`'s docstring: exp-001 is A (eligible), exp-002 is
B (measured, not eligible, a `cfg` edit of its own) and exp-003 is C, measured from A.

Wire contract these tests fix, in addition to `browse_support` and `browse_compare_support`:

- A run's `branch` is the CLI's `ref`, its `baseline` is `measured` (the CLI's `commit_sha`, `primary_metric`,
  `primary_score`) or `{"status": "not_recorded"}` when the CLI states none, and `experiments` follow the CLI's order.
  Each experiment lists `commit` (`commit_sha`), `experiment`, `outcome` and `eligible`: `true`, `false` or `null` when
  the CLI states none, never `false` for an unknown.
- An experiment detail adds `eligible`, `hypothesis` and `lesson` (`null` when the CLI states an empty text), and
  `metrics`: `[{"name", "before", "after"}]` ordered by name, over the union of the names the record's two sets state,
  each side `{"status": "measured", "value"}` (zero included) or `{"status": "unavailable"}` for a missing value.
  `abandonment` is `{"reason"}` from the CLI's `abandon_reason` (`null` reason when empty) for an abandoned record.
- The comparison's automatic base is the record's `measured_parent` when it is a commit the run records, as the
  `measured_parent` base with basis `recorded`; any other, or none, is `unavailable` with reason `unresolved_parent`.
  Nothing is inferred from order or outcomes. The default `diff` is the CLI's `show` diff, verbatim. `edits`, and the
  `diff` of a chosen `base`, come from the commits' own sources in Git. `measures` come from each record's after-set
  and `checks` from its constraints in the CLI's order.
- The studio reads no commit message and no run branch: a run is whatever the CLI lists, in a clone as much as in the
  repository it came from. A project whose records are only in the superseded commit format is not a target.
"""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from browse_compare_support import comparison_url
from browse_support import RUNS, available_image, error_kind, experiment_url, open_target, unavailable_reason
from conftest import git
from optimus_target_support import COMMIT_IDENTITY, RUN_BRANCH_PREFIX, observable_state, png_for
from recorded_support import BRANCH, RUN, STALE_ATTEMPT_NUMBER, RecordedProject, recorded_project

FULL_COMMIT = re.compile(r"[0-9a-f]{40}")
WORKFLOW_SOURCES = ("surfaces/", "template.json")


@pytest.fixture
def project(tmp_path: Path) -> RecordedProject:
    return recorded_project(tmp_path / "lighthouse")


def _list(client: TestClient, where: RecordedProject | Path) -> list[dict[str, Any]]:
    opened = open_target(client, where.target if isinstance(where, RecordedProject) else where)
    assert opened.status_code == 200, opened.text
    listed = client.get(RUNS)
    assert listed.status_code == 200, listed.text
    runs: list[dict[str, Any]] = listed.json()["runs"]
    return runs


def _run(runs: list[dict[str, Any]], branch: str = BRANCH) -> dict[str, Any]:
    return next(run for run in runs if run["branch"] == branch)


def _commit(run: dict[str, Any], experiment: str) -> str:
    return str(next(item["commit"] for item in run["experiments"] if item["experiment"] == experiment))


def _detail(client: TestClient, run: dict[str, Any], experiment: str) -> dict[str, Any]:
    reply = client.get(experiment_url(run, _commit(run, experiment)))
    assert reply.status_code == 200, reply.text
    body: dict[str, Any] = reply.json()
    return body


def _compare(client: TestClient, run: dict[str, Any], experiment: str, base: str | None = None) -> dict[str, Any]:
    reply = client.get(comparison_url(run, _commit(run, experiment), base))
    assert reply.status_code == 200, reply.text
    body: dict[str, Any] = reply.json()
    return body


def _changes(comparison: dict[str, Any]) -> list[tuple[str, str, str, object, object]]:
    assert comparison["edits"]["status"] == "available", comparison["edits"]
    return [(c["node"], c["input"], c["change"], c["before"], c["after"]) for c in comparison["edits"]["changes"]]


def _metrics(detail: dict[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    return {m["name"]: (m["before"], m["after"]) for m in detail["metrics"]}


def _git_diff(project: RecordedProject, base: str, selected: str) -> str:
    return git(project.path, "diff", "--no-ext-diff", "--no-color", base, selected, "--", *WORKFLOW_SOURCES)


def measured(value: float) -> dict[str, object]:
    return {"status": "measured", "value": value}


NOT_MEASURED = {"status": "unavailable"}


# --- The run list and the identity of a selection ---------------------------------------------------------------


def test_the_run_lists_its_baseline_and_every_experiment_in_the_clis_order_with_each_eligibility(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    assert run["baseline"] == {
        "status": "measured",
        "commit": project.commits["baseline"],
        "primary_metric": "score",
        "primary_value": 0.5,
    }
    assert [(e["experiment"], e["outcome"], e["eligible"]) for e in run["experiments"]] == [
        ("exp-001", "measured", True),
        ("exp-002", "measured", False),
        ("exp-003", "measured", True),
        ("exp-004", "measured", None),
        ("exp-005", "measured", True),
        ("exp-006", "abandoned", None),
    ]
    assert [e["commit"] for e in run["experiments"]] == [project.commits[f"exp-00{n}"] for n in range(1, 7)]


def test_a_run_without_a_measured_baseline_stays_readable_with_its_experiments(
    client: TestClient, project: RecordedProject
) -> None:
    commit = project.add_partial_run()

    run = _run(_list(client, project), "clo/experiments/run-partial")

    assert run["baseline"] == {"status": "not_recorded"}
    assert [(e["experiment"], e["commit"]) for e in run["experiments"]] == [("exp-001", commit)]
    detail = client.get(experiment_url(run, commit))
    assert detail.status_code == 200, detail.text
    assert detail.json()["image"]["status"] == "unavailable"
    assert _metrics(detail.json())["score"] == (NOT_MEASURED, measured(0.3))


def test_a_selection_keeps_its_run_commit_and_detail_when_the_branch_advances_and_after_a_restart(
    client: TestClient, make_client: Callable[..., TestClient], project: RecordedProject
) -> None:
    before_run = _run(_list(client, project))
    chosen = _detail(client, before_run, "exp-003")

    advanced = project.advance()
    after_run = _run(client.get(RUNS).json()["runs"])
    restarted = make_client(project=project.path)
    again = restarted.get(experiment_url(after_run, chosen["commit"]))

    assert [e["experiment"] for e in after_run["experiments"]][-1] == "exp-007"
    assert _commit(after_run, "exp-007") == advanced
    assert after_run["id"] == before_run["id"]
    assert _detail(client, after_run, "exp-003") == chosen
    assert again.status_code == 200 and again.json() == chosen
    assert available_image(restarted, again.json()) == png_for(RUN, 3)


def test_listing_and_reading_every_record_changes_nothing_and_asks_only_the_installed_read_commands(
    client: TestClient, project: RecordedProject
) -> None:
    before = observable_state(project.path)

    run = _run(_list(client, project))
    for item in run["experiments"]:
        assert client.get(experiment_url(run, item["commit"])).status_code == 200
        assert client.get(comparison_url(run, item["commit"])).status_code == 200
    client.get(f"{RUNS}/{run['id']}/baseline")

    assert observable_state(project.path) == before
    calls = project.invocations()
    assert {call[0] for call in calls} <= {"runs", "history", "show"}
    assert all(call[call.index("-o") + 1] == "json" for call in calls)
    assert all(Path(call[call.index("-d") + 1]).resolve() == project.path.resolve() for call in calls)
    assert any(call[0] == "history" and call[call.index("--run") + 1] == RUN for call in calls)


def test_a_repository_recording_only_the_superseded_commit_format_is_not_a_target(
    client: TestClient, tmp_path: Path
) -> None:
    old = tmp_path / "old-format"
    old.mkdir()
    git(old, "init", "-b", "main")
    (old / "README.md").write_text("an old project\n")
    git(old, "add", "README.md")
    git(old, *COMMIT_IDENTITY, "commit", "-m", "First")
    git(old, "checkout", "-b", f"{RUN_BRANCH_PREFIX}run-old")
    trailers = "CLO-Run: run-old\nCLO-Experiment: exp-001\nCLO-Outcome: success\nCLO-Primary-Metric: score\n"
    git(old, *COMMIT_IDENTITY, "commit", "--allow-empty", "-m", f"clo-exp: old\n\nChange.\n\n{trailers}CLO-Schema: 1")
    git(old, "checkout", "main")
    before = observable_state(old)

    response = open_target(client, old)

    assert response.status_code == 422 and error_kind(response) == "not_a_trellis_project"
    assert observable_state(old) == before


# --- An experiment the optimizer passed over, and the one built from its parent ----------------------------------


def test_the_measured_but_ineligible_b_sits_between_a_and_c_and_stays_selectable_with_its_measures_and_reasons(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))
    order = [e["experiment"] for e in run["experiments"]]

    b = _detail(client, run, "exp-002")
    comparison = _compare(client, run, "exp-002")

    assert order.index("exp-001") < order.index("exp-002") < order.index("exp-003")
    assert b["eligible"] is False and b["outcome"] == "measured"
    assert _metrics(b) == {"latency": (measured(5.0), measured(3.0)), "score": (measured(0.7), measured(0.9))}
    assert available_image(client, b) == png_for(RUN, 2)
    assert comparison["checks"] == [{"name": "safety", "status": "failed"}]
    assert comparison["base"]["commit"] == project.commits["exp-001"]


def test_c_names_a_by_its_full_commit_and_shows_exactly_the_change_the_cli_reports_without_bs(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))
    a, c = project.commits["exp-001"], project.commits["exp-003"]

    comparison = _compare(client, run, "exp-003")

    assert FULL_COMMIT.fullmatch(comparison["base"]["commit"])
    assert (comparison["base"]["status"], comparison["base"]["basis"], comparison["base"]["kind"]) == (
        "measured_parent",
        "recorded",
        "experiment",
    )
    assert comparison["base"]["commit"] == a and comparison["base"]["experiment"] == "exp-001"
    assert comparison["base"]["run"] == {"id": run["id"], "branch": BRANCH}
    assert comparison["diff"]["status"] == "available"
    assert comparison["diff"]["text"] == _git_diff(project, a, c)
    assert "+  steps: 7" in comparison["diff"]["text"] and "cfg: 3.0" not in comparison["diff"]["text"]
    assert _changes(comparison) == [("3", "steps", "changed", 12, 7)]


def test_the_default_diff_is_what_the_cli_reports_and_a_chosen_base_is_compared_in_git(
    client: TestClient, project: RecordedProject
) -> None:
    project.shows["exp-003"]["diff"] = "the producer's own words for this change"
    project.publish()
    run = _run(_list(client, project))
    b = project.commits["exp-002"]

    default = _compare(client, run, "exp-003")
    chosen = _compare(client, run, "exp-003", base=b)

    assert default["diff"] == {"status": "available", "text": "the producer's own words for this change"}
    assert chosen["base"]["status"] == "selected" and chosen["base"]["commit"] == b
    assert "-  cfg: 3.0" in chosen["diff"]["text"] and "+  cfg: 7.0" in chosen["diff"]["text"]
    assert _changes(chosen) == [("3", "cfg", "changed", 3.0, 7.0), ("3", "steps", "changed", 12, 7)]


def test_a_parent_the_record_does_not_state_stays_unresolved_even_when_the_preceding_commit_is_available(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))
    detail = _detail(client, run, "exp-005")

    comparison = _compare(client, run, "exp-005")

    assert comparison["base"] == {"status": "unavailable", "reason": "unresolved_parent"}
    assert comparison["edits"] == {"status": "unavailable", "reason": "base_missing"}
    assert comparison["diff"] == {"status": "unavailable", "reason": "base_missing"}
    assert [m["name"] for m in comparison["measures"]] == ["latency", "score"]
    assert available_image(client, detail) == png_for(RUN, 5)


def test_a_parent_commit_the_run_does_not_record_is_unresolved_and_is_not_replaced(
    client: TestClient, project: RecordedProject
) -> None:
    project.history[2]["measured_parent"] = "0" * 40
    project.shows["exp-003"]["measured_parent"] = "0" * 40
    project.publish()
    run = _run(_list(client, project))

    comparison = _compare(client, run, "exp-003")

    assert comparison["base"] == {"status": "unavailable", "reason": "unresolved_parent"}
    assert comparison["edits"]["status"] == "unavailable" and comparison["diff"]["status"] == "unavailable"


# --- The full measurements and what they do and do not say --------------------------------------------------------


def test_both_complete_metric_sets_keep_a_finite_zero_and_a_missing_value_apart(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    c = _detail(client, run, "exp-003")
    d = _detail(client, run, "exp-004")

    assert _metrics(c) == {"latency": (measured(5.0), measured(6.0)), "score": (measured(0.7), measured(0.0))}
    assert _metrics(d) == {"latency": (measured(6.0), measured(5.5)), "score": (measured(0.0), NOT_MEASURED)}


def test_eligibility_is_its_own_statement_and_an_unknown_one_is_neither_eligible_nor_ineligible(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    states = {name: _detail(client, run, name)["eligible"] for name in ("exp-001", "exp-002", "exp-004")}

    assert states == {"exp-001": True, "exp-002": False, "exp-004": None}
    assert _metrics(_detail(client, run, "exp-002"))["score"][1] == measured(0.9)


def test_a_comparison_states_each_record_after_set_and_the_zero_and_the_missing_value_stay_distinct(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    comparison = _compare(client, run, "exp-004")

    sides = {m["name"]: (m["selected"], m["base"]) for m in comparison["measures"]}
    assert sides == {"latency": (measured(5.5), measured(6.0)), "score": (NOT_MEASURED, measured(0.0))}
    assert [m["name"] for m in comparison["measures"]] == ["latency", "score"]


def test_an_unverified_constraint_is_reported_as_unverified_beside_the_passed_one_with_the_evidence_reference(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    comparison = _compare(client, run, "exp-003")

    assert comparison["checks"] == [{"name": "safety", "status": "passed"}, {"name": "style", "status": "unverified"}]
    assert comparison["evidence_ref"] == "clo/output/run-hist/exp-003/attempt-002/render.png"


def test_a_record_without_a_hypothesis_or_lesson_still_shows_its_real_workflow_edit(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    d = _detail(client, run, "exp-004")
    comparison = _compare(client, run, "exp-004")

    assert d["hypothesis"] is None and d["lesson"] is None
    assert comparison["base"]["commit"] == project.commits["exp-003"]
    assert _changes(comparison) == [("3", "steps", "changed", 7, 8)]
    assert "+  steps: 8" in comparison["diff"]["text"]


def test_an_abandonment_states_the_recorded_reason_and_the_missing_media_stays_apart_from_it(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    detail = _detail(client, run, "exp-006")

    assert detail["outcome"] == "abandoned"
    assert detail["abandonment"] == {"reason": "no viable change"}
    assert unavailable_reason(detail) in {"missing_file", "not_recorded"}
    assert detail["hypothesis"] == "hypothesis F" and detail["eligible"] is None


# --- The recorded execution's media, and a clone without it --------------------------------------------------------


def test_each_record_shows_the_image_of_the_attempt_it_recorded_even_with_an_earlier_attempt_beside_it(
    client: TestClient, project: RecordedProject
) -> None:
    run = _run(_list(client, project))

    served = available_image(client, _detail(client, run, "exp-003"))

    assert served == png_for(RUN, 3) and served != png_for(RUN, STALE_ATTEMPT_NUMBER)


def test_a_clone_without_media_keeps_the_history_the_measures_and_the_comparison_and_is_left_untouched(
    client: TestClient, project: RecordedProject, tmp_path: Path
) -> None:
    clone = project.clone(tmp_path / "clone", with_media=False)
    before = observable_state(clone)

    run = _run(_list(client, clone), f"origin/{BRANCH}")
    original = _compare_expectation(project)
    c = _detail(client, run, "exp-003")
    comparison = _compare(client, run, "exp-003")

    assert [e["experiment"] for e in run["experiments"]] == [f"exp-00{n}" for n in range(1, 7)]
    assert _metrics(c) == {"latency": (measured(5.0), measured(6.0)), "score": (measured(0.7), measured(0.0))}
    assert unavailable_reason(c) in {"missing_file", "not_recorded"}
    assert comparison["base"]["commit"] == original["base"] and comparison["diff"]["text"] == original["diff"]
    assert _changes(comparison) == [("3", "steps", "changed", 12, 7)]
    assert observable_state(clone) == before


def _compare_expectation(project: RecordedProject) -> dict[str, str]:
    """What the repository the clone came from says about C, from Git alone."""
    a, c = project.commits["exp-001"], project.commits["exp-003"]
    return {"base": a, "diff": _git_diff(project, a, c)}
