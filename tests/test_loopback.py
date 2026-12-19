"""The studio answers only the local machine."""

from collections.abc import Callable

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
