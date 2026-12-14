"""Shared fixtures: an isolated home, a git environment with no user configuration, and a loopback client."""

import os
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

LOOPBACK_BASE_URL = "http://127.0.0.1:8000"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home directory with no git identity, signing or hooks, as on a clean machine."""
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


@pytest.fixture
def make_client(home: Path) -> Iterator[Callable[..., TestClient]]:
    from trellis_studio.app import create_app

    opened: list[TestClient] = []

    def make(*, client_address: str = "127.0.0.1", base_url: str = LOOPBACK_BASE_URL) -> TestClient:
        client = TestClient(create_app(), base_url=base_url, client=(client_address, 50000))
        client.__enter__()
        opened.append(client)
        return client

    yield make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


def git(cwd: Path, *args: str) -> str:
    """Run real git in `cwd` with the fixture environment and return stdout."""
    result = subprocess.run(
        ["git", *args], cwd=cwd, env=os.environ, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()
