"""The studio answers only the local machine."""

import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient


def test_a_request_from_a_non_loopback_address_is_refused(make_client: Callable[..., TestClient]) -> None:
    remote = make_client(client_address="203.0.113.9")

    assert remote.get("/api/studio").status_code == 403


def test_a_loopback_client_with_a_foreign_host_header_is_refused(
    make_client: Callable[..., TestClient],
) -> None:
    rebound = make_client(base_url="http://attacker.example:8000")

    assert rebound.get("/api/studio").status_code == 403


def test_a_post_from_another_sites_page_is_refused_and_the_studios_own_is_served(
    make_client: Callable[..., TestClient],
) -> None:
    studio = make_client(base_url="http://localhost:8000")

    def submit(origin: str) -> int:
        return studio.post("/api/project/branches/main/card/submit", headers={"origin": origin}).status_code

    assert (submit("http://evil.example"), submit("null")) == (403, 403)
    assert submit("http://localhost:8000") != 403


@pytest.mark.parametrize(
    "base_url", ["http://localhost:8000", "http://[::1]:8000"]
)
def test_loopback_host_names_are_served(make_client: Callable[..., TestClient], base_url: str) -> None:
    assert make_client(base_url=base_url).get("/api/studio").status_code == 200


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def outbound_address() -> str | None:
    """The machine's non-loopback address, found without sending any packet."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            address = str(probe.getsockname()[0])
        except OSError:
            return None
    return None if address.startswith("127.") else address


@pytest.fixture
def running_studio(home: Path) -> Iterator[int]:
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "trellis_studio", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/studio", trust_env=False).raise_for_status()
                break
            except httpx.TransportError:
                if process.poll() is not None or time.monotonic() > deadline:
                    raise
                time.sleep(0.1)
        yield port
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_the_started_studio_listens_on_loopback_and_not_on_the_network_interface(
    running_studio: int,
) -> None:
    address = outbound_address()
    if address is None:
        pytest.skip("no non-loopback interface on this machine")

    with pytest.raises(OSError), socket.create_connection((address, running_studio), timeout=3):
        pass
