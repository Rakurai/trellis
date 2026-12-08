"""`trellis check`: ComfyUI health and the two endpoint tiers, against fake HTTP servers.

Expected results are written out by hand from the slice issue (#26), not produced by Trellis.
The CLI is run as a separate process with its own environment, as an operator would run it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fake_http import FakeService, closed_port_url, serve

from trellis import operations

LOCAL_KEY = "local-key-4f1c9a"
FRONTIER_KEY = "frontier-key-77b2e0"
SECRET_BODY = "body-secret-91d3"
KEYS = {"TEST_LOCAL_KEY": LOCAL_KEY, "TEST_FRONTIER_KEY": FRONTIER_KEY}


def write_config(
    config_home: Path,
    comfyui_url: str,
    local_url: str,
    frontier_url: str,
    local_var: str = "TEST_LOCAL_KEY",
    frontier_var: str = "TEST_FRONTIER_KEY",
) -> Path:
    path = config_home / "trellis" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(
        f"""\
[comfyui]
url = "{comfyui_url}"

[local]
base_url = "{local_url}/v1"
model = "local-model"
key_env = "{local_var}"

[frontier]
base_url = "{frontier_url}/v1"
model = "frontier-model"
key_env = "{frontier_var}"
"""
    )
    return path


def run_check(
    config_home: Path,
    *args: str,
    env_extra: dict[str, str] | None = None,
    unset: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in unset}
    env.update(KEYS)
    env["XDG_CONFIG_HOME"] = str(config_home)
    env.update(env_extra or {})
    for name in unset:
        env.pop(name, None)
    return subprocess.run(
        [sys.executable, "-m", "trellis", "check", *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=env,
    )


def results(proc: subprocess.CompletedProcess[str]) -> dict[str, dict[str, object]]:
    report = json.loads(proc.stdout)
    return {entry["resource"]: entry for entry in report["results"]}


@pytest.fixture
def config_home(tmp_path: Path) -> Path:
    return tmp_path / "config"


def test_all_three_reachable_report_ok_and_exit_zero(config_home: Path) -> None:
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, "--json")

    assert proc.returncode == 0, proc.stderr
    found = results(proc)
    assert set(found) == {"comfyui", "local", "frontier"}
    assert {entry["status"] for entry in found.values()} == {"ok"}
    assert {entry["reason"] for entry in found.values()} == {None}


def test_human_output_has_one_line_per_resource(config_home: Path) -> None:
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home)

    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.strip().splitlines()
    assert [line.split(":")[0] for line in lines] == ["comfyui", "local", "frontier"]
    assert all(line.split(":", 1)[1].strip() == "ok" for line in lines)


def test_requests_go_where_the_slice_says_and_each_key_only_to_its_own_tier(
    config_home: Path,
) -> None:
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        run_check(config_home, "--json")

    assert [(s.method, s.path, s.authorization) for s in comfyui.seen] == [
        ("GET", "/system_stats", None)
    ]
    assert [(s.method, s.path, s.authorization) for s in local.seen] == [
        ("GET", "/v1/models", f"Bearer {LOCAL_KEY}")
    ]
    assert [(s.method, s.path, s.authorization) for s in frontier.seen] == [
        ("GET", "/v1/models", f"Bearer {FRONTIER_KEY}")
    ]


def test_closed_comfyui_port_fails_that_resource_only(config_home: Path) -> None:
    with serve() as local, serve() as frontier:
        write_config(config_home, closed_port_url(), local.url, frontier.url)
        proc = run_check(config_home, "--json")

    assert proc.returncode != 0
    found = results(proc)
    assert (found["comfyui"]["status"], found["comfyui"]["reason"]) == ("failed", "unreachable")
    assert found["local"]["status"] == "ok"
    assert found["frontier"]["status"] == "ok"
    assert "Traceback" not in proc.stderr


def test_unhealthy_comfyui_response_is_failed_unhealthy(config_home: Path) -> None:
    with serve(status=500) as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, "--json")

    assert proc.returncode != 0
    found = results(proc)
    assert (found["comfyui"]["status"], found["comfyui"]["reason"]) == ("failed", "unhealthy")


@pytest.mark.parametrize("status", [401, 403])
def test_endpoint_rejecting_the_key_is_failed_rejected_key(config_home: Path, status: int) -> None:
    with serve() as comfyui, serve(status=status) as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, "--json")

    assert proc.returncode != 0
    found = results(proc)
    assert (found["local"]["status"], found["local"]["reason"]) == ("failed", "rejected-key")
    assert found["local"]["http_status_class"] == "4xx"
    assert found["frontier"]["status"] == "ok"


def test_other_endpoint_status_reports_its_class_without_the_body(config_home: Path) -> None:
    with serve() as comfyui, serve() as local, serve(status=503, body=SECRET_BODY) as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, "--json")

    assert proc.returncode != 0
    found = results(proc)
    assert (found["frontier"]["status"], found["frontier"]["reason"]) == (
        "failed",
        "unexpected-status",
    )
    assert found["frontier"]["http_status_class"] == "5xx"
    assert SECRET_BODY not in proc.stdout + proc.stderr


def test_a_successful_endpoint_reports_the_2xx_class(config_home: Path) -> None:
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, "--json")

    assert results(proc)["local"]["http_status_class"] == "2xx"


def test_slow_endpoint_fails_with_timeout_within_the_bound(config_home: Path) -> None:
    with serve() as comfyui, serve(delay=10) as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        started = time.monotonic()
        proc = run_check(config_home, "--json", "--timeout", "0.5")
        elapsed = time.monotonic() - started

    assert proc.returncode != 0
    found = results(proc)
    assert (found["local"]["status"], found["local"]["reason"]) == ("failed", "timeout")
    assert found["comfyui"]["status"] == "ok"
    assert elapsed < 8


def test_unset_key_variable_names_the_variable_and_sends_nothing(config_home: Path) -> None:
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, "--json", unset=("TEST_FRONTIER_KEY",))

    assert proc.returncode != 0
    found = results(proc)
    assert (found["frontier"]["status"], found["frontier"]["reason"]) == ("failed", "key-unset")
    assert found["frontier"]["variable"] == "TEST_FRONTIER_KEY"
    assert found["local"]["status"] == "ok"
    assert frontier.seen == []
    assert "Traceback" not in proc.stderr


def test_unset_key_variable_is_named_in_human_output(config_home: Path) -> None:
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        proc = run_check(config_home, unset=("TEST_LOCAL_KEY",))

    assert proc.returncode != 0
    assert "TEST_LOCAL_KEY" in proc.stdout
    assert "key-unset" in proc.stdout


def test_a_key_never_appears_in_output(config_home: Path) -> None:
    echoing = f'{{"echo": "{LOCAL_KEY} {FRONTIER_KEY} {SECRET_BODY}"}}'
    with serve() as comfyui, serve(body=echoing) as local, serve(body=echoing) as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        outputs = [
            run_check(config_home),
            run_check(config_home, "--json"),
        ]
    with serve(status=401, body=echoing) as local, serve() as comfyui, serve() as frontier:
        write_config(config_home / "second", comfyui.url, local.url, frontier.url)
        outputs.append(run_check(config_home / "second"))

    for proc in outputs:
        combined = proc.stdout + proc.stderr
        assert proc.stdout.strip(), "the check must report something for this test to mean anything"
        assert LOCAL_KEY not in combined
        assert FRONTIER_KEY not in combined
        assert SECRET_BODY not in combined


def test_missing_config_file_is_a_named_failure_not_a_traceback(config_home: Path) -> None:
    proc = run_check(config_home, "--json")

    assert proc.returncode != 0
    assert "Traceback" not in proc.stderr
    found = results(proc)
    assert set(found) == {"comfyui", "local", "frontier"}
    assert {(e["status"], e["reason"]) for e in found.values()} == {("failed", "config-missing")}


@pytest.mark.parametrize(
    "content",
    [
        "this is = = not toml [",
        '[comfyui]\nurl = "http://127.0.0.1:1"\n',
        '[comfyui]\nurl = "http://127.0.0.1:1"\n[local]\nbase_url = "http://127.0.0.1:1"\n',
        '[comfyui]\nurl = 7\n[local]\n[frontier]\n',
    ],
    ids=["not-toml", "tiers-missing", "tier-fields-missing", "wrong-type"],
)
def test_malformed_config_file_is_a_named_failure_not_a_traceback(
    config_home: Path, content: str
) -> None:
    path = config_home / "trellis" / "config.toml"
    path.parent.mkdir(parents=True)
    path.write_text(content)

    proc = run_check(config_home, "--json")

    assert proc.returncode != 0
    assert "Traceback" not in proc.stderr
    found = results(proc)
    assert {(e["status"], e["reason"]) for e in found.values()} == {("failed", "config-malformed")}


def test_config_defaults_to_dot_config_under_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(home / ".config", comfyui.url, local.url, frontier.url)
        env = {"HOME": str(home)}
        proc = run_check(
            tmp_path / "unused", "--json", env_extra=env, unset=("XDG_CONFIG_HOME",)
        )

    assert proc.returncode == 0, proc.stderr


def test_the_check_operation_is_usable_without_the_cli(
    config_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with serve() as comfyui, serve(status=401) as local, serve() as frontier:
        write_config(config_home, comfyui.url, local.url, frontier.url)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
        for name, value in KEYS.items():
            monkeypatch.setenv(name, value)

        report = operations.check_resources(timeout=5)

    assert report.ok is False
    by_resource = {entry.resource: entry for entry in report.results}
    assert [entry.resource for entry in report.results] == ["comfyui", "local", "frontier"]
    assert by_resource["comfyui"].status == "ok"
    assert (by_resource["local"].status, by_resource["local"].reason) == ("failed", "rejected-key")
    assert by_resource["frontier"].status == "ok"


def test_check_operation_report_is_ok_when_everything_is(
    config_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    services: list[FakeService]
    with serve() as comfyui, serve() as local, serve() as frontier:
        services = [comfyui, local, frontier]
        write_config(config_home, comfyui.url, local.url, frontier.url)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
        for name, value in KEYS.items():
            monkeypatch.setenv(name, value)

        report = operations.check_resources(timeout=5)

    assert report.ok is True
    assert all(len(service.seen) == 1 for service in services)
