"""A read of an external target never acts on state left under its `.git` (slice #260, S7.2, R6).

A target can hold Studio state it did not create here: a recorded attempt that still reads as running, or a trusted
handle record. A Studio project reconciles such an attempt with the engine's report and writes what it finds, and
resolves a handle through the credential store. On a read-only project the same reads answer without either, so
they change nothing, start no engine, contact no agent and never reach the credential store.
"""

import json
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from attempt_store_support import create
from browse_support import error_kind
from fake_agent import FakeAgent
from optimus_target_support import OptimusTarget, observable_state, two_runs
from read_only_support import READ_ONLY_KIND, marked_with_runs
from studio_server import Studio
from trellis_studio.app import create_app
from trellis_studio.attempt_store import AttemptStore
from trellis_studio.engine_adapter import EngineCommands
from trusted_support import MemoryKeyring

STALE_HANDLE = "stale-handle"
StartServer = Callable[..., Studio]


def stale_target(path: Path) -> tuple[OptimusTarget, str]:
    """An external target holding a recorded running attempt and a trusted handle record."""
    target = two_runs(path)
    attempt, _ = create(AttemptStore(target.path / ".git"), "0" * 40)
    state = target.path / ".git" / "trellis-studio"
    record = {"format": 1, "project_id": "stale-project", "handles": [STALE_HANDLE]}
    (state / "trusted.json").write_text(json.dumps(record))
    return target, attempt.attempt_id


@pytest.mark.parametrize(
    "path",
    ["/api/project/run-config", "/api/project/attempts/{attempt}", "/api/project/attempts/{attempt}/outputs/s/image"],
    ids=["run config", "attempt", "output image"],
)
def test_a_read_that_would_reconcile_a_stale_attempt_is_refused_and_changes_nothing(
    path: str, credential_store: MemoryKeyring, tmp_path: Path
) -> None:
    target, attempt_id = stale_target(tmp_path / "target")
    launched = tmp_path / "launched"
    engine = tmp_path / "engine.sh"
    engine.write_text(f'#!/bin/sh\necho "$@" >> "{launched}"\n')
    engine.chmod(engine.stat().st_mode | stat.S_IEXEC)
    agent = FakeAgent()
    app = create_app(
        project_path=target.path, agent=agent, engine_commands=EngineCommands((str(engine),), (str(engine),))
    )
    before = observable_state(target.path)
    credential_store.read_failure = RuntimeError("the credential store must not be read")

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        refused = studio.get(path.format(attempt=attempt_id))

    assert refused.status_code == 409, refused.text
    assert error_kind(refused) == READ_ONLY_KIND
    assert observable_state(target.path) == before
    assert agent.requests == []
    assert not launched.exists()


def test_the_trusted_listing_of_a_read_only_project_does_not_reach_the_credential_store(
    credential_store: MemoryKeyring, tmp_path: Path
) -> None:
    target, _ = stale_target(tmp_path / "target")
    before = observable_state(target.path)
    credential_store.read_failure = RuntimeError("the credential store must not be read")
    app = create_app(project_path=target.path)

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        listed = studio.get("/api/project/trusted")

    assert listed.status_code == 200, listed.text
    assert listed.json()["handles"] == []
    assert observable_state(target.path) == before


TORN_LOG = b'{"torn":'
FORK = "f" + "0" * 24


def torn_target(path: Path) -> OptimusTarget:
    """An external target holding stale conversation logs that each end in a torn final record."""
    target = two_runs(path)
    threads = target.path / ".git" / "trellis-studio" / "threads"
    for name in ("integration", FORK):
        (threads / name).mkdir(parents=True)
        (threads / name / "turns.jsonl").write_bytes(TORN_LOG)
    return target


@pytest.mark.parametrize(
    "path",
    [
        f"/api/project/forks/{FORK}",
        f"/api/project/forks/{FORK}/conversation",
        "/api/project/proposal/versions",
        f"/api/project/forks/{FORK}/proposal/versions",
        "/api/project/run-config",
    ],
    ids=["fork", "fork conversation", "proposal versions", "fork proposal versions", "run config"],
)
def test_a_studio_only_read_of_a_read_only_project_is_refused_without_repairing_a_torn_log(
    path: str, tmp_path: Path
) -> None:
    target = torn_target(tmp_path / "target")
    before = observable_state(target.path)
    app = create_app(project_path=target.path)

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        refused = studio.get(path)

    assert refused.status_code == 409, refused.text
    assert error_kind(refused) == READ_ONLY_KIND
    assert observable_state(target.path) == before


def test_the_passive_lists_of_a_read_only_project_are_empty_and_leave_a_torn_log_alone(tmp_path: Path) -> None:
    target = torn_target(tmp_path / "target")
    before = observable_state(target.path)
    app = create_app(project_path=target.path)

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        conversation = studio.get("/api/project/conversations/integration")
        forks = studio.get("/api/project/forks")

    assert conversation.status_code == 200, conversation.text
    assert conversation.json() == {"id": "integration", "title": "Integration", "revision": 0, "entries": []}
    assert forks.status_code == 200, forks.text
    assert forks.json() == {"forks": []}
    assert observable_state(target.path) == before


def test_the_event_stream_of_a_read_only_project_leaves_a_torn_log_alone(
    start_server: StartServer, tmp_path: Path
) -> None:
    target = torn_target(tmp_path / "target")
    before = observable_state(target.path)
    studio = start_server(target.path, FakeAgent())

    with studio.events() as stream:
        reported = stream.wait_for_revision(0)

    assert reported == 0
    assert observable_state(target.path) == before


def test_a_marked_project_still_repairs_a_torn_final_record_when_its_conversation_is_read(
    tmp_path: Path,
) -> None:
    marked = marked_with_runs(tmp_path / "marked")
    log = marked.path / ".git" / "trellis-studio" / "threads" / "integration" / "turns.jsonl"
    log.parent.mkdir(parents=True)
    log.write_bytes(TORN_LOG)
    app = create_app(project_path=marked.path)

    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as studio:
        conversation = studio.get("/api/project/conversations/integration")

    assert conversation.status_code == 200, conversation.text
    assert log.read_bytes() == b""
