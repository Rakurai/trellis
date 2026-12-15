"""The studio composes `ComfyUIInspector` as its source of installed node types (slice #120, R4), so a complete version
reads as ready in the real studio and an incomplete one never does. ComfyUI is a fake HTTP server on loopback, the
boundary the studio would otherwise reach."""

import json
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import make_project
from proposal_support import complete_body, saved
from studio_server import Studio
from thread_support import attach

StartServer = Callable[..., Studio]
EVERYTHING: dict[str, object] = {"LoadImage": {}, "SaveImage": {}, "KSampler": {}}


@contextmanager
def fake_comfyui(catalogue: Mapping[str, object]) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = json.dumps(catalogue).encode() if self.path == "/object_info" else b"{}"
            self.send_response(200 if self.path == "/object_info" else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


def newest_readiness(studio: Studio) -> dict[str, object]:
    reference = attach(studio.http, "structure").json()
    version = saved(studio.http, complete_body(reference["id"]))
    shown = studio.http.get(f"/api/project/proposal/versions/{version['id']}").json()
    readiness: dict[str, object] = shown["readiness"]
    return readiness


def test_a_complete_version_reads_as_ready_when_the_studios_comfyui_has_every_node_type(
    start_server: StartServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with fake_comfyui(EVERYTHING) as address:
        monkeypatch.setenv("TRELLIS_COMFYUI_URL", address)
        studio = start_server(make_project(tmp_path / "project"))

        readiness = newest_readiness(studio)

    assert readiness == {"kind": "ready"}


def test_a_node_type_that_comfyui_lacks_is_named_and_the_version_is_never_ready(
    start_server: StartServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with fake_comfyui({"LoadImage": {}}) as address:
        monkeypatch.setenv("TRELLIS_COMFYUI_URL", address)
        studio = start_server(make_project(tmp_path / "project"))

        readiness = newest_readiness(studio)

    assert readiness["kind"] == "incomplete"
    problems = readiness["problems"]
    assert isinstance(problems, list)
    assert [(p["code"], p["subject"]) for p in problems] == [("node_type_not_installed", "SaveImage")]


def test_an_unreachable_comfyui_is_unavailable_with_its_own_explanation_and_never_none_installed(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"))

    readiness = newest_readiness(studio)

    assert readiness["kind"] == "incomplete"
    problems = readiness["problems"]
    assert isinstance(problems, list)
    assert [(p["code"], p["subject"]) for p in problems] == [("node_types_unavailable", "node types")]
    assert "could not be reached" in problems[0]["message"]
    assert "No source" not in problems[0]["message"]
