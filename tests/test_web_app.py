"""The studio serves the built web application beside the API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trellis_studio.app import create_app

LOOPBACK_BASE_URL = "http://127.0.0.1:8000"


@pytest.fixture
def web_root(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<html>studio</html>")
    (root / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside")
    return root


def served(root: Path) -> TestClient:
    return TestClient(create_app(root), base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000))


def test_assets_and_client_routes_are_served_from_the_build(web_root: Path) -> None:
    client = served(web_root)

    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/").text == "<html>studio</html>"
    assert client.get("/conversations/integration").text == "<html>studio</html>"
