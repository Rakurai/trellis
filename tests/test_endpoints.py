"""Endpoint tier check against a fake HTTP server."""

from __future__ import annotations

import http.server
import socket
import threading

import pytest

from tests.fake_http import closed_port_url, serve
from trellis.endpoints import check_endpoint
from trellis.models import CheckResult

KEY = "sk-secret-key-value"


@pytest.fixture(autouse=True)
def _loopback_bypasses_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """urllib honors proxy variables; a pattern like `127.0.0.*` does not match loopback there."""
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")


def test_2xx_is_ok() -> None:
    with serve(status=200) as service:
        result = check_endpoint("local", service.url, KEY, timeout=2)
    assert (result.resource, result.status, result.reason) == ("local", "ok", None)
    assert result.http_status_class == "2xx"


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key(status: int) -> None:
    with serve(status=status) as service:
        result = check_endpoint("frontier", service.url, KEY, timeout=2)
    assert (result.status, result.reason, result.http_status_class) == (
        "failed",
        "rejected-key",
        "4xx",
    )


@pytest.mark.parametrize(
    ("status", "klass"), [(404, "4xx"), (500, "5xx"), (503, "5xx"), (302, "3xx")]
)
def test_other_status_is_unexpected(status: int, klass: str) -> None:
    with serve(status=status) as service:
        result = check_endpoint("local", service.url, KEY, timeout=2)
    assert (result.status, result.reason, result.http_status_class) == (
        "failed",
        "unexpected-status",
        klass,
    )


def test_connection_error_is_unreachable() -> None:
    result = check_endpoint("local", closed_port_url(), KEY, timeout=2)
    assert (result.status, result.reason, result.http_status_class) == (
        "failed",
        "unreachable",
        None,
    )


def test_no_answer_in_time_is_timeout() -> None:
    with serve(delay=1.5) as service:
        result = check_endpoint("local", service.url, KEY, timeout=0.2)
    assert (result.status, result.reason) == ("failed", "timeout")


@pytest.mark.parametrize("suffix", ["", "/"])
def test_request_path_and_bearer_header(suffix: str) -> None:
    with serve() as service:
        check_endpoint("local", service.url + suffix, KEY, timeout=2)
    assert [(s.method, s.path, s.authorization) for s in service.seen] == [
        ("GET", "/models", f"Bearer {KEY}")
    ]


def test_base_url_path_is_kept() -> None:
    with serve() as service:
        check_endpoint("local", service.url + "/v1/", KEY, timeout=2)
    assert [s.path for s in service.seen] == ["/v1/models"]


def test_redirect_is_not_followed_and_the_other_server_sees_nothing() -> None:
    with serve() as other:
        result = _check_redirecting_to(other.url)
        assert (result.status, result.reason, result.http_status_class) == (
            "failed",
            "unexpected-status",
            "3xx",
        )
        assert other.seen == []


def _check_redirecting_to(target_url: str) -> CheckResult:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", target_url + "/models")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        return check_endpoint("frontier", base, KEY, 2)
    finally:
        server.shutdown()
        server.server_close()


def test_echoed_key_and_body_never_reach_the_result() -> None:
    body = f"leaked body {KEY} marker-body-text"
    for status in (200, 401, 500):
        with serve(status=status, body=body) as service:
            result = check_endpoint("local", service.url, KEY, timeout=2)
        dumped = result.model_dump_json() + repr(result)
        assert KEY not in dumped
        assert "marker-body-text" not in dumped


@pytest.mark.parametrize("bad_key", ["line1\nline2-secret", "caf\u00e9-secret", "tab\there-secret"])
def test_unusable_key_is_a_failed_result_naming_the_variable_only(bad_key: str) -> None:
    with serve() as service:
        result = check_endpoint("local", service.url, bad_key, timeout=2, key_variable="MY_KEY")
    assert (result.status, result.reason, result.variable) == (
        "failed",
        "invalid-request",
        "MY_KEY",
    )
    assert "secret" not in result.model_dump_json() + repr(result)
    assert service.seen == []


@pytest.mark.parametrize("base_url", ["not a url", "http://[::1", "http://127.0.0.1:99999/x"])
def test_malformed_base_url_is_a_failed_result_without_the_key(base_url: str) -> None:
    result = check_endpoint("local", base_url, KEY, timeout=2, key_variable="MY_KEY")
    assert result.status == "failed"
    assert result.reason in ("invalid-request", "unreachable")
    assert result.variable is None
    assert KEY not in result.model_dump_json()


def test_garbage_server_response_is_a_failed_result() -> None:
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
        result = check_endpoint(
            "local", f"http://127.0.0.1:{server.getsockname()[1]}", KEY, timeout=2
        )
    finally:
        thread.join(timeout=5)
        server.close()
    assert (result.status, result.reason) == ("failed", "unexpected-status")
    assert KEY not in result.model_dump_json()
