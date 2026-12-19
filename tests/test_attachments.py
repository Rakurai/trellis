"""Uploaded files: kept by id, served back as stored, and a ComfyUI export converted when it is stored."""

import json
from collections.abc import Callable
from pathlib import Path

from clo_support import FakeClo
from conftest import make_project
from fake_agent import FakeAgent
from fake_clo import CONVERTED
from studio_server import Studio
from thread_support import PNG, attach, repository_state, state_root

StartServer = Callable[..., Studio]


def test_an_upload_is_kept_by_id_and_served_back_byte_for_byte_with_its_name_and_type(
    start_server: StartServer, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project, FakeAgent())
    before = repository_state(project)

    uploaded = attach(studio.http, PNG, "../pose.png")

    body = uploaded.json()
    assert uploaded.status_code == 201
    assert (body["name"], body["media_type"], body["size"]) == ("pose.png", "image/png", len(PNG))
    served = studio.http.get(f"/api/project/attachments/{body['id']}")
    assert (served.status_code, served.content, served.headers["content-type"]) == (200, PNG, "image/png")
    assert state_root(project) in (state_root(project) / "attachments" / body["id"] / "pose.png").parents
    assert repository_state(project) == before


def test_a_ui_export_is_stored_converted_and_a_refused_conversion_stores_nothing_and_says_why(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    project = make_project(tmp_path / "project")
    studio = start_server(project, FakeAgent())
    export = json.dumps({"nodes": [{"id": 1}], "links": []}).encode()

    stored = attach(studio.http, export, "flow.json").json()
    fake_clo.script(**{"import": {"fail": {"code": "IMPORT_FAILED", "message": "Node 7 has no type."}}})
    refused = attach(studio.http, export, "broken.json")

    assert json.loads(studio.http.get(f"/api/project/attachments/{stored['id']}").content) == CONVERTED
    assert (refused.status_code, refused.json()["error"]["kind"]) == (422, "attachment_invalid")
    assert refused.json()["error"]["message"] == "Node 7 has no type."
    assert len(list((state_root(project) / "attachments").iterdir())) == 1


def test_an_attachment_that_does_not_exist_is_not_found(start_server: StartServer, tmp_path: Path) -> None:
    studio = start_server(make_project(tmp_path / "project"), FakeAgent())

    missing = studio.http.get(f"/api/project/attachments/{'f' * 32}")

    assert (missing.status_code, missing.json()["error"]["kind"]) == (404, "attachment_not_found")
