"""An external Optimus target is read-only through every route, and a marked Studio project keeps its actions
(slice #260, S7.1 to S7.3, R1, R2, R6), through real routes and real Git.

The whole `.git` directory is part of the comparison, so a lock file, a state directory, a reference, a new ref or a
rewritten index is a failure. The Studio Agent is a fake that records any reply it is asked to start, the engine
commands are a script that records any launch, and the credential store is the in-memory one every test gets, so an
attempted action cannot reach an agent, an engine, a render or the developer's own store. The wire contract is stated
in `read_only_support`.
"""

import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from browse_support import RUNS, available_image, error_kind, experiment_url, open_target
from conftest import make_project
from fake_agent import FakeAgent
from optimus_target_support import observable_state, two_runs
from read_only_support import LOCATION_WRITE, PNG_BYTES, READ_ONLY_KIND, WRITES, Write, marked_with_runs
from trellis_studio.app import create_app
from trellis_studio.engine_adapter import EngineCommands
from trusted_support import MemoryKeyring, Response

READS = (
    "/api/project/runs",
    "/api/project/conversations/integration",
    "/api/project/forks",
    "/api/project/references",
    "/api/project/trusted",
)


class Harness:
    """A studio over `project` with a fake agent and an engine script that records any launch."""

    def __init__(self, project: Path, scratch: Path) -> None:
        self.project = project
        self.agent = FakeAgent()
        self.launched = scratch / "launched"
        engine = scratch / "engine.sh"
        engine.write_text(f'#!/bin/sh\necho "$@" >> "{self.launched}"\n')
        engine.chmod(engine.stat().st_mode | stat.S_IEXEC)
        self.commands = EngineCommands((str(engine),), (str(engine),))

    def app(self, *, started: bool = True) -> TestClient:
        app = create_app(
            project_path=self.project if started else None, agent=self.agent, engine_commands=self.commands
        )
        return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))


def attempt(studio: TestClient, write: Write) -> Response:
    if write.multipart:
        fields = {key: str(value) for key, value in (write.body or {}).items()}
        return studio.post(write.path, data=fields, files={"file": ("pose.png", PNG_BYTES, "image/png")})
    return studio.request(write.method, write.path, json=write.body)


def browse_everything(studio: TestClient) -> int:
    listed = studio.get(RUNS)
    assert listed.status_code == 200, listed.text
    browsed = 0
    for run in listed.json()["runs"]:
        for experiment in run["experiments"]:
            detail = studio.get(experiment_url(run, experiment["commit"]))
            assert detail.status_code == 200, detail.text
            available_image(studio, detail.json())
            browsed += 1
    for path in READS:
        assert studio.get(path).status_code == 200, path
    return browsed


def test_an_external_target_reports_that_it_is_read_only(client: TestClient, tmp_path: Path) -> None:
    external = two_runs(tmp_path / "external")

    opened = open_target(client, external)

    assert opened.status_code == 200, opened.text
    assert opened.json()["read_only"] is True
    assert client.get("/api/studio").json()["project"]["read_only"] is True


@pytest.mark.parametrize("with_runs", [True, False], ids=["marked with recorded runs", "marked without runs"])
def test_a_studio_project_is_not_reported_read_only_even_when_it_holds_recorded_runs(
    client: TestClient, tmp_path: Path, with_runs: bool
) -> None:
    path = marked_with_runs(tmp_path / "project").path if with_runs else make_project(tmp_path / "project")

    opened = open_target(client, path)

    assert opened.status_code == 200, opened.text
    assert opened.json()["read_only"] is False
    assert client.get("/api/studio").json()["project"]["read_only"] is False


@pytest.mark.parametrize("write", WRITES, ids=[write.label for write in WRITES])
def test_every_write_to_an_external_target_is_refused_before_anything_is_looked_up_and_changes_nothing(
    write: Write, credential_store: MemoryKeyring, tmp_path: Path
) -> None:
    target = two_runs(tmp_path / "target")
    harness = Harness(target.path, tmp_path)
    before = observable_state(target.path)

    with harness.app() as studio:
        refused = attempt(studio, write)

    assert refused.status_code == 409, refused.text
    assert error_kind(refused) == READ_ONLY_KIND
    assert "read-only" in refused.json()["error"]["message"].lower()
    assert observable_state(target.path) == before
    assert harness.agent.requests == []
    assert not harness.launched.exists()
    assert credential_store.entries == {}


def test_the_refusals_are_the_whole_set_of_write_routes_so_a_new_route_cannot_slip_past(tmp_path: Path) -> None:
    app = create_app(project_path=None)
    declared = {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        if path.startswith("/api/project/")
        for method in methods
        if method != "get"
    }
    covered = {(write.method, _template(write.path)) for write in WRITES} | {LOCATION_WRITE}

    assert {_normal(item) for item in declared} == {_normal(item) for item in covered}


def _template(path: str) -> str:
    """The route template a concrete test path belongs to."""
    parts = path.split("/")
    replaced = {
        "ref-1": "{reference_id}",
        "codename": "{handle}",
        "reply-1": "{reply_id}",
        "fork-1": "{fork_id}",
        "0" * 40: "{attempt_id}",
    }
    return "/".join(replaced.get(part, part) for part in parts)


def _normal(item: tuple[str, str]) -> tuple[str, str]:
    """A route with its parameter names removed, so the tests do not pin the application's names for them."""
    method, path = item
    return method, "/".join("{}" if part.startswith("{") else part for part in path.split("/"))


def test_cold_open_browse_attempted_writes_and_a_restart_leave_every_file_ref_and_index_unchanged(
    tmp_path: Path,
) -> None:
    target = two_runs(tmp_path / "target")
    harness = Harness(target.path, tmp_path)
    before = observable_state(target.path)

    with harness.app() as first:
        assert browse_everything(first) == 5
        for write in WRITES:
            assert attempt(first, write).status_code == 409, write.label
        assert first.put(LOCATION_WRITE[1], json={"location": "integration"}).status_code == 200
        assert browse_everything(first) == 5
    with harness.app() as restarted:
        assert restarted.get("/api/studio").json()["project"]["read_only"] is True
        assert browse_everything(restarted) == 5

    assert observable_state(target.path) == before
    assert harness.agent.requests == []
    assert not harness.launched.exists()


def test_a_message_to_an_external_target_never_contacts_the_agent(tmp_path: Path) -> None:
    """The fake-agent probe of slice #234, now showing refusal on an external target (S7.3)."""
    target = two_runs(tmp_path / "target")
    harness = Harness(target.path, tmp_path)
    before = observable_state(target.path)

    with harness.app() as studio:
        sent = studio.post("/api/project/conversations/integration/messages", json={"text": "What can you read?"})

    assert sent.status_code == 409, sent.text
    assert error_kind(sent) == READ_ONLY_KIND
    assert harness.agent.requests == []
    assert observable_state(target.path) == before


def test_a_studio_project_with_recorded_runs_keeps_its_references_trusted_values_and_conversation(
    credential_store: MemoryKeyring, tmp_path: Path
) -> None:
    marked = marked_with_runs(tmp_path / "marked")
    harness = Harness(marked.path, tmp_path)

    with harness.app() as studio:
        attached = attempt(studio, WRITES[0])
        registered = attempt(studio, WRITES[2])
        sent = attempt(studio, WRITES[4])

    assert attached.status_code == 201, attached.text
    assert registered.status_code == 200, registered.text
    assert sent.status_code == 202, sent.text
    assert len(harness.agent.requests) == 1
    assert list(credential_store.entries.values()) == ["TRELLIS-CANARY-260"]
    assert (marked.path / ".git" / "trellis-studio").is_dir()
