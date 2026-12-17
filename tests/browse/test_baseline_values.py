"""A baseline's recorded measure and an abandonment reason are read as stated (slice #248, S4.3; slice #276, R2b).

Real routes and real Git on disposable targets; nothing is launched or written to the target.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_history_support import (
    _commit_on,  # pyright: ignore[reportPrivateUsage]
    advance,
    baseline_directory,
    begin_measured,
    empty_target,
)
from browse_support import RUNS, available_image, error_kind, experiment_url, open_listed
from optimus_target_support import (
    IMAGE_FILE,
    NEWER,
    OLDER,
    PRIMARY_METRIC,
    ExperimentSpec,
    png_for,
    recorded_abandon_note,
    sha256,
)


def test_a_measured_zero_is_a_value_and_not_an_absence(client: TestClient, tmp_path: Path) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER, value=0.0)

    run = open_listed(client, target)[target.branch(OLDER)]
    detail = client.get(f"{RUNS}/{run['id']}/baseline").json()

    assert run["baseline"]["primary_value"] == 0.0  # type: ignore[index]
    assert detail["primary_value"] == 0.0 and detail["primary_metric"] == PRIMARY_METRIC


@pytest.mark.parametrize("stated", ["N/A", "nan", "inf", "soon"])
def test_a_measure_the_record_does_not_state_as_a_number_is_an_explicit_absence_and_the_baseline_stays(
    client: TestClient, tmp_path: Path, stated: str
) -> None:
    target = empty_target(tmp_path / "target")
    commit = begin_measured(target, OLDER, value=stated)

    run = open_listed(client, target)[target.branch(OLDER)]
    detail = client.get(f"{RUNS}/{run['id']}/baseline").json()

    assert run["baseline"] == {
        "status": "measured",
        "commit": commit,
        "primary_metric": PRIMARY_METRIC,
        "primary_value": None,
    }
    assert detail["primary_value"] is None and detail["commit"] == commit


def test_every_verified_output_of_a_four_output_baseline_is_retrievable_from_its_own_link(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    directory = baseline_directory(target, OLDER)
    manifest = json.loads((directory / "manifest.json").read_text())
    template = manifest["replicas"][0]["outputs"][0]
    images = {(replica, node): png_for(OLDER, 10 * replica + int(node)) for replica in (0, 1) for node in ("7", "9")}
    replicas: list[dict[str, object]] = []
    for replica in (0, 1):
        outputs = []
        for node in ("7", "9"):
            name = f"outputs/replica-{replica}/{node}-0.png"
            (directory / name).parent.mkdir(parents=True, exist_ok=True)
            (directory / name).write_bytes(images[(replica, node)])
            identity = template["identity"] | {"replica_index": replica, "node_id": node}
            outputs.append(template | {"identity": identity, "file": name, "sha256": sha256(images[(replica, node)])})
        replicas.append({"replica_index": replica, "seeds": {}, "outputs": outputs})
    manifest["replicas"] = replicas
    (directory / "manifest.json").write_text(json.dumps(manifest))
    (directory / IMAGE_FILE).unlink()
    advance(target, OLDER, ExperimentSpec(1))

    run = open_listed(client, target)[target.branch(OLDER)]
    detail = client.get(f"{RUNS}/{run['id']}/baseline").json()

    assert detail["image"]["status"] == "unavailable" and detail["image"]["reason"] == "unsupported_layout"
    assert len(detail["outputs"]) == 4
    assert {available_image(client, output) for output in detail["outputs"]} == set(images.values())
    assert [error_kind(client.get(f"{RUNS}/{run['id']}/baseline/outputs/5/7/0/image"))] == ["output_not_found"]


def test_an_abandonment_reason_is_read_exactly_as_the_record_states_it(client: TestClient, tmp_path: Path) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))
    reason = "the sampler change had no viable effect"
    commit = advance(target, OLDER, ExperimentSpec(2, "abandoned", abandon_reason=reason))
    run = open_listed(client, target)[target.branch(OLDER)]

    reply = client.get(experiment_url(run, commit))

    assert reply.json()["abandonment"] == {"reason": reason}
    assert recorded_abandon_note(OLDER, 2) in reply.text


def test_the_run_list_stays_light_while_the_experiment_detail_carries_the_recorded_prose(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))
    commit = advance(target, OLDER, ExperimentSpec(2, "abandoned"))
    run = open_listed(client, target)[target.branch(OLDER)]

    assert recorded_abandon_note(OLDER, 2) not in client.get(RUNS).text
    assert recorded_abandon_note(OLDER, 2) in client.get(experiment_url(run, commit)).text


def test_an_abandoned_record_that_states_no_reason_has_an_absent_one(client: TestClient, tmp_path: Path) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    advance(target, OLDER, ExperimentSpec(1))
    message = (
        f"clo-abandoned: exp-002\n\nCLO-Run: {OLDER}\nCLO-Experiment: exp-002\nCLO-Outcome: abandoned\nCLO-Schema: 1"
    )
    commit = _commit_on(target, OLDER, message)
    run = open_listed(client, target)[target.branch(OLDER)]

    reply = client.get(experiment_url(run, commit)).json()

    assert reply["outcome"] == "abandoned" and reply["abandonment"] == {"reason": None}


def test_a_run_with_only_a_measured_baseline_is_listed_beside_runs_that_have_nothing_recorded(
    client: TestClient, tmp_path: Path
) -> None:
    target = empty_target(tmp_path / "target")
    begin_measured(target, OLDER)
    _commit_on(target, NEWER, f"clo: start run {NEWER}")

    runs = open_listed(client, target)

    assert list(runs) == [target.branch(OLDER)]
