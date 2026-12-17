"""The browse contract of slice #234, stated as plain JSON independent of the studio's own models.

`GET /api/project/runs` lists the open project's run threads: `{"runs": [{"id", "branch", "experiments": [...]}]}`.
`id` is opaque and only ever read back from a response. `branch` is the producer's branch name, a label. Each
experiment is `{"commit", "experiment", "outcome"}`: the full commit identifier, the experiment id the record states
(`exp-001`, which repeats in every run) and the outcome label the record states (`success`, `revise`, `abandoned`).

`GET /api/project/runs/{run id}/experiments/{commit}` is one experiment: `{"run": {"id", "branch"}, "commit",
"experiment", "outcome", "image"}`. `image` is `{"status": "available", "media_type", "url"}`, or `{"status":
"unavailable", "reason", "message"}` with `reason` one of `not_recorded`, `missing_file`, `unsafe_path`,
`identity_mismatch` and `unsupported_layout`. An unknown run answers 404 `run_not_found`, and a commit that is not
an experiment of that run answers 404 `experiment_not_found`.
"""

import json
from pathlib import Path
from typing import Any, Protocol

import httpx
from fastapi.testclient import TestClient

from optimus_target_support import Experiment, OptimusTarget


class Reply(Protocol):
    """What a test reads of a response, whether the in-process client or a served studio's client made it."""

    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...

    def json(self) -> Any: ...


RUNS = "/api/project/runs"
UNAVAILABLE_REASONS = {"not_recorded", "missing_file", "unsafe_path", "identity_mismatch", "unsupported_layout"}


def open_target(client: TestClient | httpx.Client, target: OptimusTarget | Path) -> Reply:
    directory = target.path if isinstance(target, OptimusTarget) else target
    return client.post("/api/projects/open", json={"directory": str(directory)})


def open_listed(client: TestClient | httpx.Client, target: OptimusTarget) -> dict[str, dict[str, object]]:
    """Open `target`, and return its run threads keyed by the producer's branch name."""
    opened = open_target(client, target)
    assert opened.status_code == 200, opened.text
    listed = client.get(RUNS)
    assert listed.status_code == 200, listed.text
    return {run["branch"]: run for run in listed.json()["runs"]}


def experiment_url(run: dict[str, object], commit: str) -> str:
    return f"{RUNS}/{run['id']}/experiments/{commit}"


def read_experiment(
    client: TestClient | httpx.Client, runs: dict[str, dict[str, object]], experiment: Experiment, target: OptimusTarget
) -> Reply:
    return client.get(experiment_url(runs[target.branch(experiment.run)], experiment.commit))


def available_image(client: TestClient | httpx.Client, detail: dict[str, object]) -> bytes:
    """The bytes the studio serves for an experiment whose image it reports as available."""
    image = detail["image"]
    assert isinstance(image, dict) and image["status"] == "available", detail
    served = client.get(str(image["url"]))
    assert served.status_code == 200, served.text
    assert served.headers["content-type"] == "image/png"
    return served.content


def unavailable_reason(detail: dict[str, object]) -> str:
    image = detail["image"]
    assert isinstance(image, dict) and image["status"] == "unavailable", detail
    assert isinstance(image["message"], str) and image["message"]
    reason = image["reason"]
    assert reason in UNAVAILABLE_REASONS
    return str(reason)


def error_kind(response: Reply) -> str:
    body = response.json()
    return str(body["error"]["kind"])


def listed_experiments(run: dict[str, object]) -> dict[str, dict[str, object]]:
    """A run's listed experiments keyed by the experiment id each record states."""
    experiments = run["experiments"]
    assert isinstance(experiments, list)
    return {item["experiment"]: item for item in experiments}


def whole_text(*bodies: object) -> str:
    return json.dumps(bodies)
