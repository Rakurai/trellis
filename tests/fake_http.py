"""A fake HTTP server standing in for ComfyUI and the endpoint tiers.

It records each request's method, path and Authorization header, and answers every path with one
canned status, body and delay, so a test can say what the service looked like and what it was sent.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Seen:
    method: str
    path: str
    authorization: str | None


@dataclass
class FakeService:
    """The canned answer and the requests received. Change `status` or `delay` between calls."""

    url: str
    status: int = 200
    body: str = "{}"
    delay: float = 0.0
    seen: list[Seen] = field(default_factory=list)


@contextmanager
def serve(status: int = 200, body: str = "{}", delay: float = 0.0) -> Iterator[FakeService]:
    service = FakeService(url="", status=status, body=body, delay=delay)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            service.seen.append(Seen("GET", self.path, self.headers.get("Authorization")))
            time.sleep(service.delay)
            payload = service.body.encode()
            try:
                self.send_response(service.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    service.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield service
    finally:
        server.shutdown()
        server.server_close()


def closed_port_url() -> str:
    """A loopback URL with nothing listening on it."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}"
