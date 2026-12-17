"""The committed OpenAPI document is what the TypeScript API types are generated from."""

import json
from pathlib import Path

COMMITTED = Path(__file__).resolve().parents[1] / "web" / "openapi.json"


def test_committed_openapi_document_matches_the_application(home: Path) -> None:
    from trellis_studio.app import create_app

    assert json.loads(COMMITTED.read_text()) == create_app().openapi()


ASSIGNABLE_ROLES = {"subject", "structure", "pose", "palette", "style", "texture", "other"}


def _enum(schema: dict[str, object], schemas: dict[str, dict[str, object]]) -> set[object]:
    """The values a property schema allows, following a reference to a named vocabulary."""
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return _enum(schemas[ref.rsplit("/", 1)[-1]], schemas)
    values = schema.get("enum")
    assert isinstance(values, list), schema
    return set(values)


def test_the_reference_role_vocabulary_reaches_the_api_document(home: Path) -> None:
    """Slice #223, R1: the form and the generated types read the roles from the document."""
    from trellis_studio.app import create_app

    document = create_app().openapi()
    schemas = document["components"]["schemas"]
    view = schemas["ReferenceView"]
    body_ref = document["paths"]["/api/project/references"]["post"]["requestBody"]["content"]["multipart/form-data"][
        "schema"
    ]["$ref"]
    body = schemas[body_ref.rsplit("/", 1)[-1]]

    assert "role" in view["required"]
    assert _enum(view["properties"]["role"], schemas) == ASSIGNABLE_ROLES | {"unassigned"}
    assert "role" in body["required"]
    assert _enum(body["properties"]["role"], schemas) == ASSIGNABLE_ROLES
