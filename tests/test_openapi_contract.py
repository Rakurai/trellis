"""The committed OpenAPI document is what the TypeScript API types are generated from."""

import json
from pathlib import Path

COMMITTED = Path(__file__).resolve().parents[1] / "web" / "openapi.json"


def test_committed_openapi_document_matches_the_application(home: Path) -> None:
    from trellis_studio.app import create_app

    assert json.loads(COMMITTED.read_text()) == create_app().openapi()


