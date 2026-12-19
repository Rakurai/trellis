"""The committed OpenAPI document is what the TypeScript API types are generated from."""

import json
from pathlib import Path

COMMITTED = Path(__file__).resolve().parents[1] / "web" / "openapi.json"


def test_committed_openapi_document_matches_the_application(home: Path) -> None:
    from trellis_studio.app import create_app

    assert json.loads(COMMITTED.read_text()) == create_app().openapi()


def test_an_attachment_is_described_by_its_name_type_and_size_and_uploaded_with_only_its_file(home: Path) -> None:
    from trellis_studio.app import create_app

    document = create_app().openapi()
    schemas = document["components"]["schemas"]
    view = schemas["AttachmentView"]
    upload = document["paths"]["/api/project/branches/{branch}/attachments"]["post"]
    body_ref = upload["requestBody"]["content"]["multipart/form-data"]["schema"]["$ref"]
    body = schemas[body_ref.rsplit("/", 1)[-1]]

    assert set(view["properties"]) == {"id", "name", "media_type", "size"}
    assert set(view["required"]) == set(view["properties"])
    assert set(body["properties"]) == {"file"} and set(body["required"]) == {"file"}
