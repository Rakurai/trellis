"""The loopback file route (AC5, AC7): `GET /api/project/items/{id}/file?path=<absolute path>` serves a file only when
its path, resolved through `..` and symlinks, lies inside one of the item's runs' `output_dir` or is the item's
`artifact`. Every other path is refused with 404 `output_not_found`; the loopback checks of P4 are unchanged."""

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from clo_support import FakeClo
from conftest import make_project
from contract_documents import World, script
from fake_agent import FakeAgent
from fake_clo import PNG
from studio_server import Studio

StartServer = Callable[..., Studio]


class Files:
    """A studio over one iteration `i1` with two files in its run, a workflow and secrets outside every output dir."""

    def __init__(self, start_server: StartServer, tmp_path: Path, fake_clo: FakeClo) -> None:
        world = World(tmp_path / "work")
        self.document = world.partial("i1")
        self.other = world.iteration("i2")
        self.output_dir = Path(self.document["runs"][0]["output_dir"])
        self.artifact = Path(self.document["artifact"])
        self.outside = tmp_path / "work" / "secret.txt"
        self.outside.write_text("secret")
        self.elsewhere = tmp_path / "elsewhere"
        self.elsewhere.mkdir()
        (self.elsewhere / "stolen.png").write_bytes(b"stolen")
        exploration = world.exploration("x1", [world.iteration("t1")])
        self.nested = Path(exploration["tries"][0]["runs"][0]["output_dir"]) / "t1.png"
        fake_clo.script(documents=script({"main": [exploration, self.document, self.other]}))
        self.studio = start_server(make_project(tmp_path / "project"), FakeAgent())

    def get(self, item: str, path: Path | str, **headers: str) -> Any:
        return self.studio.http.get(f"/api/project/items/{item}/file", params={"path": str(path)}, headers=headers)

    def refused(self, item: str, path: Path | str) -> None:
        response = self.get(item, path)
        assert response.status_code == 404, f"{path} was served"
        assert response.json()["error"]["kind"] == "output_not_found"
        assert b"secret" not in response.content and b"stolen" not in response.content


def test_a_file_inside_a_run_output_dir_and_the_artifact_are_served_with_their_own_type(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)

    image = files.get("i1", files.output_dir / "image.png")
    workflow = files.get("i1", files.artifact)
    nested = files.get("t1", files.nested)

    assert (image.status_code, image.content, image.headers["content-type"]) == (200, PNG, "image/png")
    assert image.headers["x-content-type-options"] == "nosniff"
    assert (workflow.status_code, workflow.content) == (200, b"{}")
    assert workflow.headers["content-type"].startswith("application/json")
    assert (nested.status_code, nested.content) == (200, PNG)


def test_a_path_outside_every_output_dir_or_not_absolute_is_refused(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)

    files.refused("i1", files.outside)
    files.refused("i1", files.output_dir.parent)
    files.refused("i1", files.output_dir)
    files.refused("i1", "image.png")
    files.refused("i1", "outputs/i1/r1/image.png")


def test_a_path_that_climbs_out_of_the_output_dir_with_dotdot_is_refused(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)

    files.refused("i1", f"{files.output_dir}/../../../secret.txt")
    files.refused("i1", f"{files.output_dir}/image.png/../../../../secret.txt")
    files.refused("i1", f"{files.artifact.parent}/../../secret.txt")


def test_a_symlink_that_leads_out_of_the_output_dir_or_the_artifact_is_refused(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    os.symlink(files.outside, files.output_dir / "link.png")
    os.symlink(files.elsewhere, files.output_dir / "linked-dir")
    other = files.artifact.parent / "second.json"
    os.symlink(files.outside, other)

    files.refused("i1", files.output_dir / "link.png")
    files.refused("i1", files.output_dir / "linked-dir" / "stolen.png")
    files.refused("i1", other)


def test_a_symlink_that_stays_inside_the_output_dir_is_served(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    os.symlink(files.output_dir / "image.png", files.output_dir / "alias.png")

    served = files.get("i1", files.output_dir / "alias.png")

    assert (served.status_code, served.content) == (200, PNG)


def test_the_files_of_one_iteration_are_not_served_for_another(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)

    files.refused("i2", files.output_dir / "image.png")
    files.refused("i2", files.artifact)


def test_a_missing_file_is_refused_alone_and_the_other_files_are_still_served(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    (files.output_dir / "image.png").unlink()

    files.refused("i1", files.output_dir / "image.png")
    mask = files.get("i1", files.output_dir / "mask.png")

    assert (mask.status_code, mask.content) == (200, PNG)
    page = files.studio.http.get("/api/project/branches/main/history").json()
    assert [item["id"] for item in page["items"]] == ["x1", "i1", "i2"]
    assert page["items"][1]["runs"][0]["file_count"] == 2


def test_the_loopback_checks_apply_to_the_file_route_as_to_every_other(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    image = files.output_dir / "image.png"

    foreign_host = files.get("i1", image, Host="evil.example")
    foreign_origin = files.get("i1", image, Origin="http://evil.example")

    assert (foreign_host.status_code, foreign_origin.status_code) == (403, 403)
    assert PNG not in foreign_host.content + foreign_origin.content


def test_a_path_with_a_nul_byte_is_refused_like_any_other_outside_path(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)

    response = files.studio.http.get("/api/project/items/i1/file", params={"path": f"{files.output_dir}/a\x00b.png"})

    assert response.status_code == 404
    assert response.json()["error"]["kind"] == "output_not_found"


def test_only_an_image_is_shown_in_place_and_any_other_file_is_sandboxed_as_a_download(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    page = files.output_dir / "page.html"
    page.write_text("<script>alert(1)</script>")

    image = files.get("i1", files.output_dir / "image.png")
    other = files.get("i1", page)

    assert "content-disposition" not in image.headers and "content-security-policy" not in image.headers
    assert other.headers["content-disposition"] == "attachment"
    assert other.headers["content-security-policy"] == "sandbox"


def test_an_svg_is_sandboxed_like_any_file_that_is_not_a_raster_image(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    drawing = files.output_dir / "drawing.svg"
    drawing.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')

    svg = files.get("i1", drawing)
    image = files.get("i1", files.output_dir / "image.png")

    assert svg.status_code == 200 and svg.content == drawing.read_bytes()
    assert svg.headers["content-security-policy"] == "sandbox"
    assert svg.headers["content-disposition"] == "attachment"
    assert svg.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in image.headers and "content-disposition" not in image.headers


def test_a_file_that_is_there_and_cannot_be_read_is_not_reported_missing(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    locked = files.output_dir / "locked.png"
    locked.write_bytes(b"png")
    locked.chmod(0)
    try:
        unreadable = files.get("i1", locked)
        absent = files.get("i1", files.output_dir / "gone.png")
    finally:
        locked.chmod(0o600)

    assert absent.status_code == 404 and absent.json()["error"]["kind"] == "output_not_found"
    assert unreadable.status_code == 500
    assert unreadable.json()["error"]["kind"] == "output_unreadable"
    assert "Permission denied" in unreadable.json()["error"]["message"]


def test_the_artifact_is_served_byte_for_byte_as_a_download(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    written = b'{"nodes": [{"title": "caf\xc3\xa9"}],\r\n"stray": "\xff\xfe"}\n\n'
    files.artifact.write_bytes(written)

    workflow = files.get("i1", files.artifact)

    assert (workflow.status_code, workflow.content) == (200, written)
    assert workflow.headers["content-disposition"] == "attachment"


def test_an_artifact_that_names_a_directory_or_cannot_be_read_fails_with_an_existing_kind(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    files = Files(start_server, tmp_path, fake_clo)
    files.artifact.chmod(0)
    try:
        unreadable = files.get("i1", files.artifact)
    finally:
        files.artifact.chmod(0o600)
    files.artifact.unlink()
    files.artifact.mkdir()
    (files.artifact / "workflow.json").write_text("secret")

    directory = files.get("i1", files.artifact)

    assert (unreadable.status_code, unreadable.json()["error"]["kind"]) == (500, "output_unreadable")
    assert "Permission denied" in unreadable.json()["error"]["message"]
    assert (directory.status_code, directory.json()["error"]["kind"]) == (404, "output_not_found")
    assert b"secret" not in directory.content
