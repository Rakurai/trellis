"""The fake `clo` and `comfy-opt` make the Git history and files the studio reads, and refuse the way Optimus does."""

import json
import signal
import subprocess
from pathlib import Path

import pytest

from clo_support import FakeClo, wait_until
from conftest import git


def run(cwd: Path, program: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([program, *arguments], cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    directory = tmp_path / "project"
    directory.mkdir()
    assert run(directory, "clo", "start", "--platform", "comfy-opt", "--project", "demo").returncode == 0
    return directory


def optimize(project: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return run(project, "clo", "optimize", "--branch", "main", *arguments, "-o", "json")


def test_start_makes_a_setup_commit_that_is_not_a_card_and_a_checkout_that_ignores_renders(project: Path) -> None:
    assert git(project, "log", "--format=%s") == "clo: start"
    assert "CLO-Outcome" not in git(project, "log", "--format=%B")
    assert (project / "clo/manifest.json").is_file()
    assert git(project, "status", "--porcelain") == ""


def test_a_change_commits_a_card_with_its_files_trailers_and_a_render_outside_it(project: Path, tmp_path: Path) -> None:
    goal = tmp_path / "goal.yaml"
    goal.write_text("axes: []\n")

    done = optimize(project, "--instruction", "Make it red", "--file", f"goal.yaml={goal}")

    assert (done.returncode, json.loads(done.stdout)) == (0, {"stop_reason": "Reached the goal"})
    message = git(project, "log", "-1", "--format=%B")
    assert message.startswith("clo-change: Make it red")
    assert "CLO-Outcome: measured" in message and "CLO-Output-Dir: run-1/exp-001/attempt-001" in message
    assert '"metrics_after"' in message
    assert git(project, "show", "HEAD:goal.yaml") == "axes: []"
    assert (project / "clo/output/run-1/exp-001/attempt-001/manifest.json").is_file()
    assert git(project, "status", "--porcelain") == ""


def test_an_abandoned_try_is_an_empty_marker_commit_with_its_reason_and_stage(project: Path, fake_clo: FakeClo) -> None:
    fake_clo.script(optimize=[{"do": "abandon", "reason": "repairs_exhausted", "stage": "render"}])
    before = git(project, "rev-parse", "HEAD^{tree}")

    optimize(project, "--experiment")

    message = git(project, "log", "-1", "--format=%B")
    assert "CLO-Outcome: abandoned" in message and "CLO-Abandoned: repairs_exhausted" in message
    assert "CLO-Stage: render" in message
    assert git(project, "rev-parse", "HEAD^{tree}") == before


def test_a_run_holds_the_lock_refuses_a_second_run_and_exits_130_on_sigint(project: Path, fake_clo: FakeClo) -> None:
    fake_clo.script(optimize=[{"do": "hold"}])
    first = subprocess.Popen(
        ["clo", "optimize", "--branch", "main", "-o", "json"], cwd=project, stderr=subprocess.PIPE, text=True
    )
    fake_clo.wait_until_holding()

    second = optimize(project)
    first.send_signal(signal.SIGINT)
    wait_until(lambda: first.poll() is not None, "the held run to exit")

    assert json.loads(second.stderr)["code"] == "RUN_IN_PROGRESS"
    assert first.returncode == 130 and first.stderr is not None
    assert json.loads(first.stderr.read())["code"] == "interrupted"


def test_a_failure_prints_one_error_line_and_commits_nothing(project: Path, fake_clo: FakeClo) -> None:
    fake_clo.script(optimize=[{"do": "fail", "code": "ENDPOINT_UNCONFIGURED", "message": "No endpoint."}])

    failed = optimize(project)

    assert (failed.returncode, json.loads(failed.stderr)["code"]) == (1, "ENDPOINT_UNCONFIGURED")
    assert git(project, "rev-list", "--count", "HEAD") == "1"


def integrate(project: Path, branch: str, message: str = "m") -> subprocess.CompletedProcess[str]:
    return run(project, "clo", "integrate", "--branch", branch, "--into", "main", "--message", message, "-o", "json")


def test_integrate_squashes_the_branch_into_main_and_deletes_it_unless_main_moved(project: Path) -> None:
    git(project, "branch", "integrate-1")
    optimize(project)
    stale = integrate(project, "integrate-1")
    git(project, "branch", "integrate-2")
    run(project, "clo", "optimize", "--branch", "integrate-2", "-o", "json")

    done = integrate(project, "integrate-2", "Land it")

    assert json.loads(stale.stderr)["code"] == "TARGET_MOVED"
    assert done.returncode == 0
    assert git(project, "log", "-1", "--format=%s", "main") == "clo-integrate: Land it"
    assert git(project, "rev-list", "--count", "main") == "3"
    assert git(project, "branch", "--list", "integrate-*").split() == ["integrate-1"]


def test_import_writes_the_converted_workflow_where_asked(tmp_path: Path) -> None:
    source, output = tmp_path / "ui.json", tmp_path / "api.json"
    source.write_text('{"nodes": [], "links": []}')

    done = run(tmp_path, "comfy-opt", "import", str(source), "--output", str(output))

    assert done.returncode == 0 and json.loads(output.read_text()) != json.loads(source.read_text())
