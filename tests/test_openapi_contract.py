"""The committed OpenAPI document is what the TypeScript API types are generated from."""

import json
from pathlib import Path

COMMITTED = Path(__file__).resolve().parents[1] / "web" / "openapi.json"


def test_committed_openapi_document_matches_the_application(home: Path) -> None:
    from trellis_studio.app import create_app

    assert json.loads(COMMITTED.read_text()) == create_app().openapi()


def test_getting_an_attempt_declares_the_unreadable_run_config_failure(home: Path) -> None:
    """Slice #120, R5: the generated client must know the 422 an attempt's unreadable run config answers with."""
    from trellis_studio.app import create_app

    responses = create_app().openapi()["paths"]["/api/project/attempts/{attempt_id}"]["get"]["responses"]

    assert responses["422"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ErrorResponse"}
