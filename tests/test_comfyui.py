"""`check_health` reports ComfyUI's health from `/system_stats` as a `CheckResult`."""

from __future__ import annotations

from tests.fake_http import closed_port_url, serve
from trellis.comfyui import check_health


def test_a_2xx_answer_is_ok() -> None:
    with serve(status=200) as service:
        result = check_health(service.url, timeout=2.0)
    assert (result.resource, result.status, result.reason) == ("comfyui", "ok", None)
    assert result.http_status_class == "2xx"


def test_the_request_is_a_bare_get_of_system_stats() -> None:
    with serve() as service:
        check_health(service.url + "/", timeout=2.0)
    assert [(s.method, s.path, s.authorization) for s in service.seen] == [
        ("GET", "/system_stats", None)
    ]


def test_a_closed_port_is_unreachable() -> None:
    result = check_health(closed_port_url(), timeout=2.0)
    assert (result.status, result.reason) == ("failed", "unreachable")
    assert result.http_status_class is None


def test_an_unresolvable_host_is_unreachable() -> None:
    result = check_health("http://no-such-host.invalid", timeout=2.0)
    assert (result.status, result.reason) == ("failed", "unreachable")


def test_a_slow_answer_is_a_timeout() -> None:
    with serve(delay=1.0) as service:
        result = check_health(service.url, timeout=0.2)
    assert (result.status, result.reason) == ("failed", "timeout")


def test_a_5xx_answer_is_unhealthy() -> None:
    with serve(status=503, body="secret detail") as service:
        result = check_health(service.url, timeout=2.0)
    assert (result.status, result.reason, result.http_status_class) == (
        "failed",
        "unhealthy",
        "5xx",
    )


def test_a_4xx_answer_is_unhealthy() -> None:
    with serve(status=404) as service:
        result = check_health(service.url, timeout=2.0)
    assert (result.reason, result.http_status_class) == ("unhealthy", "4xx")


def test_a_redirect_is_not_followed() -> None:
    with serve(status=302) as service:
        result = check_health(service.url, timeout=2.0)
    assert (result.reason, result.http_status_class) == ("unhealthy", "3xx")
    assert len(service.seen) == 1


def test_malformed_url_is_a_failed_result_not_an_exception() -> None:
    result = check_health("http://[::1", timeout=2.0)
    assert result.status == "failed"
    assert result.reason in ("invalid-request", "unreachable")


def test_garbage_response_is_unhealthy() -> None:
    import socket
    import threading

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)

    def answer() -> None:
        conn, _ = server.accept()
        conn.recv(4096)
        conn.sendall(b"this is not http\r\n\r\n")
        conn.close()

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    try:
        result = check_health(f"http://127.0.0.1:{server.getsockname()[1]}", timeout=2.0)
    finally:
        thread.join(timeout=5)
        server.close()
    assert (result.status, result.reason) == ("failed", "unhealthy")
