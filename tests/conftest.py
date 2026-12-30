from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trellis_studio.app import create_app


@pytest.fixture
def make_client(tmp_path: Path) -> Callable[..., TestClient]:
    def client(client_address: str = "127.0.0.1", base_url: str = "http://127.0.0.1:8765") -> TestClient:
        return TestClient(create_app(home=tmp_path), client=(client_address, 8888), base_url=base_url)

    return client
