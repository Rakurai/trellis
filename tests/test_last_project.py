"""The per-user record of the last open project and a project path given at startup, with real processes and git."""

import json
import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import MARKER_FILE, StudioProcess, git, make_project

StartStudio = Callable[..., StudioProcess]
MakeClient = Callable[..., TestClient]


def record_file(home: Path) -> Path:
    return home / ".trellis" / "last-project.json"


def write_record(home: Path, content: str) -> None:
    record_file(home).parent.mkdir(exist_ok=True)
    record_file(home).write_text(content)


def recorded(path: Path) -> str:
    return json.dumps({"format": 1, "path": str(path.resolve())})


def project_view(path: Path) -> dict[str, object]:
    return {"name": path.name, "path": str(path.resolve()), "main": {"kind": "empty", "revision_count": 0}}


def test_creating_a_project_records_it_in_the_per_user_directory_and_not_in_the_project(
    client: TestClient, home: Path, tmp_path: Path
) -> None:
    target = tmp_path / "lighthouse"

    client.post("/api/projects", json={"directory": str(target)}).raise_for_status()

    assert json.loads(record_file(home).read_text()) == {"format": 1, "path": str(target.resolve())}
    assert git(target, "status", "--porcelain") == ""
    assert git(target, "ls-tree", "-r", "--name-only", "HEAD") == MARKER_FILE


def test_opening_a_project_records_it_and_a_later_open_elsewhere_replaces_the_record(
    make_client: MakeClient, home: Path, tmp_path: Path
) -> None:
    first, second = make_project(tmp_path / "first"), make_project(tmp_path / "second")

    make_client().post("/api/projects/open", json={"directory": str(first)}).raise_for_status()
    assert json.loads(record_file(home).read_text())["path"] == str(first.resolve())
    make_client().post("/api/projects/open", json={"directory": str(second)}).raise_for_status()

    assert json.loads(record_file(home).read_text()) == {"format": 1, "path": str(second.resolve())}


@pytest.mark.parametrize("how_it_ends", ["crash", "stop"])
def test_a_restarted_studio_given_no_path_reopens_the_recorded_project(
    start_studio: StartStudio, tmp_path: Path, how_it_ends: str
) -> None:
    target = tmp_path / "lighthouse"
    first = start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()
    first.kill() if how_it_ends == "crash" else first.stop()

    body = start_studio().http.get("/api/studio").json()

    assert body["project"] == project_view(target)
    assert body["open_failure"] is None
    assert body["location"] == "integration"


def test_a_path_given_at_startup_opens_that_project_and_takes_precedence_over_the_record(
    start_studio: StartStudio, home: Path, tmp_path: Path
) -> None:
    recorded_project, given = make_project(tmp_path / "recorded"), make_project(tmp_path / "given")
    write_record(home, recorded(recorded_project))

    studio = start_studio(given)

    body = studio.http.get("/api/studio").json()
    assert body["project"] == project_view(given)
    assert json.loads(record_file(home).read_text())["path"] == str(given.resolve())
    other = start_studio()
    assert other.http.post("/api/projects/open", json={"directory": str(recorded_project)}).status_code == 200


def test_a_relative_startup_path_is_resolved_against_the_working_directory(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "lighthouse")

    studio = start_studio("lighthouse", cwd=tmp_path)

    assert studio.http.get("/api/studio").json()["project"] == project_view(target)


def test_a_startup_path_that_cannot_be_opened_is_reported_and_the_record_is_not_used_instead(
    start_studio: StartStudio, home: Path, tmp_path: Path
) -> None:
    recorded_project = make_project(tmp_path / "recorded")
    write_record(home, recorded(recorded_project))
    missing = tmp_path / "gone"

    studio = start_studio(missing)

    body = studio.http.get("/api/studio").json()
    assert body["project"] is None
    assert body["location"] is None
    assert body["open_failure"]["kind"] == "directory_missing"
    assert str(missing) in body["open_failure"]["message"]
    assert json.loads(record_file(home).read_text())["path"] == str(recorded_project.resolve())

    opened = studio.http.post("/api/projects/open", json={"directory": str(recorded_project)})
    assert opened.status_code == 200
    assert studio.http.get("/api/studio").json()["open_failure"] is None


def test_the_operator_can_create_a_project_after_a_recorded_project_failed_to_open(
    make_client: MakeClient, home: Path, tmp_path: Path
) -> None:
    write_record(home, recorded(tmp_path / "gone"))
    client = make_client()
    assert client.get("/api/studio").json()["open_failure"]["kind"] == "directory_missing"

    created = client.post("/api/projects", json={"directory": str(tmp_path / "fresh")})

    assert created.status_code == 201
    body = client.get("/api/studio").json()
    assert body["open_failure"] is None
    assert body["project"]["name"] == "fresh"


def test_each_cause_a_recorded_project_cannot_open_is_reported_with_its_own_message_and_nothing_opens(
    make_client: MakeClient, home: Path, tmp_path: Path
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "notes.txt").write_text("keep me")
    bad_marker = make_project(tmp_path / "bad-marker")
    (bad_marker / MARKER_FILE).write_text("not json")
    git(bad_marker, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-am", "break the marker")
    held = make_project(tmp_path / "held")
    holder = make_client()
    holder.post("/api/projects/open", json={"directory": str(held)}).raise_for_status()
    cases = {
        "directory_missing": tmp_path / "gone",
        "not_a_trellis_project": plain,
        "project_marker_invalid": bad_marker,
        "project_open_elsewhere": held,
    }

    failures = {}
    for kind, target in cases.items():
        write_record(home, recorded(target))
        body = make_client().get("/api/studio").json()
        assert body["project"] is None
        assert body["open_failure"]["kind"] == kind
        assert str(target) in body["open_failure"]["message"]
        failures[kind] = body["open_failure"]["message"]

    assert len(set(failures.values())) == len(cases)
    assert (plain / "notes.txt").read_text() == "keep me"
    assert sorted(path.name for path in plain.iterdir()) == ["notes.txt"]


@pytest.mark.parametrize(
    "content",
    [
        None,
        "",
        "not json",
        "[1]",
        '{"format": 2, "path": "/somewhere"}',
        '{"format": 1}',
        '{"format": 1, "path": ""}',
        '{"format": 1, "path": "relative/project"}',
    ],
)
def test_a_missing_or_malformed_record_means_no_project_recorded_and_says_nothing(
    make_client: MakeClient, home: Path, content: str | None
) -> None:
    if content is not None:
        write_record(home, content)

    body = make_client().get("/api/studio").json()

    assert body["project"] is None
    assert body["open_failure"] is None
    assert body["location"] is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_an_unreadable_record_means_no_project_recorded_and_says_nothing(make_client: MakeClient, home: Path) -> None:
    write_record(home, '{"format": 1, "path": "/somewhere"}')
    record_file(home).chmod(0)
    try:
        body = make_client().get("/api/studio").json()
    finally:
        record_file(home).chmod(stat.S_IRUSR | stat.S_IWUSR)

    assert body["project"] is None
    assert body["open_failure"] is None


def test_a_malformed_record_is_replaced_when_a_project_is_opened(
    make_client: MakeClient, home: Path, tmp_path: Path
) -> None:
    target = make_project(tmp_path / "project")
    write_record(home, "not json")

    make_client().post("/api/projects/open", json={"directory": str(target)}).raise_for_status()

    assert json.loads(record_file(home).read_text()) == {"format": 1, "path": str(target.resolve())}
    assert [entry.name for entry in record_file(home).parent.iterdir()] == ["last-project.json"]


def test_a_record_that_cannot_be_written_does_not_stop_a_project_opening(
    client: TestClient, home: Path, tmp_path: Path
) -> None:
    (home / ".trellis").write_text("a file where the directory should be")
    target = tmp_path / "lighthouse"

    response = client.post("/api/projects", json={"directory": str(target)})

    assert response.status_code == 201
    assert client.get("/api/studio").json()["project"] == project_view(target)
    assert not any(home.rglob("last-project.json"))


def test_a_recorded_project_that_was_deleted_is_reported_and_never_shown_as_an_empty_project(
    start_studio: StartStudio, tmp_path: Path
) -> None:
    target = tmp_path / "lighthouse"
    first = start_studio()
    first.http.post("/api/projects", json={"directory": str(target)}).raise_for_status()
    first.stop()
    shutil.rmtree(target)

    body = start_studio().http.get("/api/studio").json()

    assert body["project"] is None
    assert body["open_failure"]["kind"] == "directory_missing"
    assert not target.exists()
