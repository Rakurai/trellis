"""The committed OpenAPI document is what the TypeScript API types are generated from."""

import json
from pathlib import Path

COMMITTED = Path(__file__).resolve().parents[1] / "web" / "openapi.json"


def test_committed_openapi_document_matches_the_application(home: Path) -> None:
    from trellis_studio.app import create_app

    assert json.loads(COMMITTED.read_text()) == create_app().openapi()


def test_a_reference_is_described_by_its_purpose_and_file_and_attached_with_only_those(home: Path) -> None:
    from trellis_studio.app import create_app

    document = create_app().openapi()
    schemas = document["components"]["schemas"]
    view = schemas["ReferenceView"]
    body_ref = document["paths"]["/api/project/references"]["post"]["requestBody"]["content"]["multipart/form-data"][
        "schema"
    ]["$ref"]
    body = schemas[body_ref.rsplit("/", 1)[-1]]

    assert set(view["properties"]) == {"id", "purpose", "filename", "media_type", "size_bytes", "added_at"}
    assert set(view["required"]) == set(view["properties"])
    assert set(body["properties"]) == {"file", "purpose"}
    assert set(body["required"]) == {"file", "purpose"}
