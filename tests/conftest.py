"""Shared fixtures: an isolated home, a git environment with no user configuration, and a loopback client."""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
import pytest
from fastapi.testclient import TestClient

from clo_support import FakeClo, start_project

if TYPE_CHECKING:
    from fake_agent import FakeAgent
    from studio_server import Studio

LOOPBACK_BASE_URL = "http://127.0.0.1:8000"


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home directory with no git identity, signing or hooks, as on a clean machine.

    Every test gets it, so nothing can read or write the developer's real ~/.trellis."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / "no-such-gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("NAME", "EMAIL"):
        monkeypatch.delenv(f"GIT_AUTHOR_{name}", raising=False)
        monkeypatch.delenv(f"GIT_COMMITTER_{name}", raising=False)
    monkeypatch.delenv("EMAIL", raising=False)
    return home


@pytest.fixture(autouse=True)
def fake_clo(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> FakeClo:
    """`clo` and `comfy-opt` on the search path are the stand-in (`fake_clo.py`), whatever a developer has installed.
    Its script and call log are in the directory `$FAKE_CLO_DIR` names."""
    bin_directory = tmp_path_factory.mktemp("clo-bin")
    for program in ("clo", "comfy-opt"):
        shim = bin_directory / program
        shim.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).with_name("fake_clo.py")}" {program} "$@"\n'
        )
        shim.chmod(0o755)
    control = tmp_path_factory.mktemp("clo-control")
    monkeypatch.setenv("FAKE_CLO_DIR", str(control))
    monkeypatch.setenv("PATH", f"{bin_directory}{os.pathsep}{os.environ.get('PATH', '')}")
    return FakeClo(control)


@pytest.fixture
def make_client(home: Path) -> Iterator[Callable[..., TestClient]]:
    from trellis_studio.app import create_app

    opened: list[TestClient] = []

    def make(
        *, client_address: str = "127.0.0.1", base_url: str = LOOPBACK_BASE_URL, project: Path | None = None
    ) -> TestClient:
        app = create_app(project_path=project) if project else create_app()
        client = TestClient(app, base_url=base_url, client=(client_address, 50000))
        client.__enter__()
        opened.append(client)
        return client

    yield make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


def git(cwd: Path, *args: str, input: str | None = None) -> str:  # noqa: A002 - mirrors `subprocess.run`
    """Run real git in `cwd` with the fixture environment, optionally feeding `input` on stdin, and return stdout."""
    result = subprocess.run(
        ["git", *args], cwd=cwd, env=os.environ, capture_output=True, text=True, check=True, input=input
    )
    return result.stdout.strip()


def make_project(path: Path) -> Path:
    """A project as the fake `clo start` makes it, independent of the studio's own code."""
    return start_project(path)


class StudioProcess:
    """A real studio process on a free loopback port, talked to without proxy settings."""

    def __init__(self, project: Path | str | None = None, cwd: Path | None = None) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = int(probe.getsockname()[1])
        self.process = subprocess.Popen(
            [sys.executable, "-m", "trellis_studio", *([str(project)] if project else []), "--port", str(self.port)],
            cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", trust_env=False, timeout=30)
        deadline = time.monotonic() + 30
        while True:
            try:
                self.http.get("/api/studio").raise_for_status()
                return
            except httpx.TransportError:
                if self.process.poll() is not None or time.monotonic() > deadline:
                    self.stop()
                    raise
                time.sleep(0.1)

    def kill(self) -> None:
        """End the process without any cleanup, as a crash does."""
        self.process.kill()
        self.process.wait(timeout=10)

    def stop(self) -> None:
        self.http.close()
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)


@pytest.fixture
def start_studio(home: Path) -> Iterator[Callable[..., StudioProcess]]:
    started: list[StudioProcess] = []

    def start(project: Path | str | None = None, cwd: Path | None = None) -> StudioProcess:
        studio = StudioProcess(project, cwd)
        started.append(studio)
        return studio

    yield start
    for studio in started:
        studio.stop()


@pytest.fixture
def start_server(home: Path) -> Iterator[Callable[..., "Studio"]]:
    """Starts a studio served over loopback in this process; every one is stopped when the test ends."""
    from studio_server import Studio

    started: list[Studio] = []

    def start(project: Path | None, agent: "FakeAgent | None" = None) -> Studio:
        studio = Studio(project, agent)
        started.append(studio)
        return studio

    yield start
    for studio in started:
        studio.stop()
