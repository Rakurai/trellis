"""The command line the browser specs build their recorded projects with makes the scenario the Python tests use.

`python tests/recorded_support.py build|advance|clone` runs here as the end-to-end helper runs it, in a directory the
test owns, and what it prints is checked against what the studio reads through the stand-in `clo`. No browser, no
engine and no model.
"""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from browse_support import RUNS, available_image, experiment_url, open_target, unavailable_reason
from optimus_target_support import OptimusTarget
from recorded_support import BRANCH, LATER_BRANCH, reopen

COMMAND = Path(__file__).resolve().parents[1] / "recorded_support.py"


def _run(*arguments: str | Path) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, str(COMMAND), *map(str, arguments)], capture_output=True, text=True, check=True, env=os.environ
    )
    printed: dict[str, Any] = json.loads(done.stdout)
    return printed


def _picture(encoded: str) -> bytes:
    return base64.b64decode(encoded)


def _runs(client: TestClient, path: str) -> dict[str, dict[str, Any]]:
    assert open_target(client, OptimusTarget(Path(path), {})).status_code == 200
    return {run["branch"]: run for run in client.get(RUNS).json()["runs"]}


def _detail(client: TestClient, run: dict[str, Any], commit: str) -> dict[str, Any]:
    reply = client.get(experiment_url(run, commit))
    assert reply.status_code == 200, reply.text
    detail: dict[str, Any] = reply.json()
    return detail


def test_build_prints_the_commits_and_pictures_the_studio_reads_for_both_runs_and_the_baseline(
    client: TestClient, tmp_path: Path
) -> None:
    described = _run("build", tmp_path / "scratch" / "lighthouse", "--baseline-evidence", "file")
    runs = _runs(client, described["path"])
    hist, later = runs[BRANCH], runs[LATER_BRANCH]

    assert [e["commit"] for e in hist["experiments"]] == [described["commits"][f"exp-00{n}"] for n in range(1, 7)]
    assert [e["commit"] for e in later["experiments"]] == [described["later"]["commit"]]
    assert later["baseline"] == {"status": "not_recorded"}
    for name, encoded in described["images"].items():
        commit = described["commits"][name]
        assert available_image(client, _detail(client, hist, commit)) == _picture(encoded), name
    assert available_image(client, _detail(client, later, described["later"]["commit"])) == _picture(
        described["later"]["image"]
    )
    baseline = client.get(f"{RUNS}/{hist['id']}/baseline").json()
    assert available_image(client, baseline) == _picture(described["baseline_image"])
    assert _picture(described["stale_image"]) != _picture(described["images"]["exp-003"])


def test_build_can_lay_out_damaged_slots_and_give_the_abandoned_record_a_picture(
    client: TestClient, tmp_path: Path
) -> None:
    described = _run("build", tmp_path / "scratch" / "lighthouse", "--slots", "damaged", "--abandoned-media")
    runs = _runs(client, described["path"])
    hist = runs[BRANCH]

    outputs = _detail(client, hist, described["commits"]["exp-001"])["outputs"]
    shown = {(o["replica"], o["node"], o["index"]): o for o in outputs}
    assert "exp-001" not in described["images"]
    assert len(outputs) == len(described["slots"]) == 6
    for slot in described["slots"]:
        output = shown[(slot["replica"], slot["node"], slot["index"])]
        if slot["kind"] == "good":
            assert available_image(client, output) == _picture(slot["image"])
        else:
            assert output["image"]["status"] == "unavailable", slot
    abandoned = _detail(client, hist, described["commits"]["exp-006"])
    assert available_image(client, abandoned) == _picture(described["images"]["exp-006"])


def test_advance_appends_exp_007_to_the_built_project_and_leaves_the_earlier_selection_alone(
    client: TestClient, tmp_path: Path
) -> None:
    described = _run("build", tmp_path / "scratch" / "lighthouse")
    runs = _runs(client, described["path"])
    chosen = _detail(client, runs[BRANCH], described["commits"]["exp-003"])

    advanced = _run("advance", described["path"])
    after = {run["branch"]: run for run in client.get(RUNS).json()["runs"]}

    assert [e["experiment"] for e in after[BRANCH]["experiments"]][-1] == "exp-007"
    assert after[BRANCH]["experiments"][-1]["commit"] == advanced["commit"]
    assert _detail(client, after[BRANCH], described["commits"]["exp-003"]) == chosen
    assert available_image(client, _detail(client, after[BRANCH], advanced["commit"])) == _picture(advanced["image"])
    assert reopen(Path(described["path"])).commits["exp-007"] == advanced["commit"]


def test_clone_keeps_the_history_and_leaves_the_media_behind_unless_asked(
    client: TestClient, tmp_path: Path
) -> None:
    described = _run("build", tmp_path / "scratch" / "lighthouse")
    without = _run("clone", described["path"], tmp_path / "scratch" / "bare")
    with_media = _run("clone", described["path"], tmp_path / "scratch" / "full", "--with-media")

    bare = _runs(client, without["path"])[without["branch"]]
    commit = described["commits"]["exp-003"]

    assert [e["experiment"] for e in bare["experiments"]] == [f"exp-00{n}" for n in range(1, 7)]
    assert unavailable_reason(_detail(client, bare, commit)) in {"missing_file", "not_recorded"}
    assert (Path(with_media["path"]) / "clo" / "output").is_dir()
