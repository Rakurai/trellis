"""The lifecycle of a project's own ComfyUI, against a stand-in server started the same way."""

import json
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from trellis_studio import comfyui

SERVER = """
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        queued = [1] if Path("queued").exists() else []
        if self.path == "/queue" and queued:
            Path("still_queued" if Path("queue_seen").exists() else "queue_seen").touch()
        body = {"system": {"argv": sys.argv}, "queue_running": queued, "queue_pending": []}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def log_message(self, *args): pass
HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), Handler).serve_forever()
"""


def until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def make_project(root: Path) -> str:
    (root / ".trellis").mkdir(parents=True)
    settings = comfyui.project_settings(root, {})
    for path in comfyui.directories(root).values():
        Path(path).mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"name": "P", "adapter": "comfy-opt", "settings": settings}))
    return str(settings["comfyui_url"])


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "ComfyUI"
    (folder / ".venv" / "bin").mkdir(parents=True)
    python = folder / ".venv" / "bin" / "python"
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    python.chmod(0o755)
    (folder / "main.py").write_text(SERVER)
    monkeypatch.setattr(comfyui, "KEEPER_SECONDS", 0.1)
    monkeypatch.setenv("LOAM_URL", "http://127.0.0.1:9")
    return folder


def test_comfyui_outlives_studio_only_while_it_has_work(tmp_path: Path, install: Path) -> None:
    root = tmp_path / "project"
    url = make_project(root)
    keeper = threading.Thread(target=comfyui.keep, args=(root, install, "no-such-clo"), daemon=True)
    with comfyui.studio_lock(root):
        keeper.start()
        until(lambda: comfyui.serves(url, root))
        assert not comfyui.serves(url, tmp_path / "other")
        assert comfyui.project_settings(root, {"comfyui_url": url})["comfyui_url"] == url
        assert comfyui.project_settings(tmp_path / "other", {"comfyui_url": url})["comfyui_url"] != url
        (install / "queued").touch()
    try:
        until((install / "still_queued").exists)
        assert comfyui.serves(url, root)
    finally:
        (install / "queued").unlink()
    keeper.join(15)
    assert not keeper.is_alive()
    assert not comfyui.serves(url, root)


def test_a_shared_instance_is_replaced_by_the_projects_own(tmp_path: Path) -> None:
    saved = {"comfyui_url": "http://127.0.0.1:8188", "workflows_dir": "/shared/workflows", "other": 1}
    settings = comfyui.project_settings(tmp_path, saved)
    assert int(settings["comfyui_url"].rpartition(":")[2]) in comfyui.PORTS
    assert settings["workflows_dir"] == str(tmp_path / "comfy/user/default/workflows")
    assert settings["other"] == 1


def test_instance_with_the_right_user_but_different_output_root_is_not_reused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import Mock

    argv = comfyui.command(tmp_path, tmp_path, "8200")
    reply = Mock()
    reply.json.return_value = {"system": {"argv": argv}}
    monkeypatch.setattr("trellis_studio.comfyui.httpx.get", Mock(return_value=reply))
    assert comfyui.serves("http://127.0.0.1:8200", tmp_path)
    argv[argv.index("--output-directory") + 1] = str(tmp_path / "other")
    assert not comfyui.serves("http://127.0.0.1:8200", tmp_path)
