"""The attempt store: idempotent create-or-get, one active attempt per branch, durable records, retained images."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trellis_studio.attempt_store import (
    Attempt,
    AttemptRecordInvalid,
    AttemptState,
    AttemptStore,
    Binding,
    EngineRun,
    OutputToRetain,
)

STARTED = datetime(2026, 1, 1, 12, 30, tzinfo=UTC)
BINDINGS = [Binding(slot="face", reference="ref-1", purpose="identity")]


def launch(attempt_id: str) -> EngineRun:
    return EngineRun(
        run_id=f"run-{attempt_id}", run_directory="/runs/x", process_id=4242, process_started_at=STARTED
    )


def create(
    store: AttemptStore,
    version: str,
    branch: str = "integration",
    launcher: Callable[[str], EngineRun] = launch,
) -> tuple[Attempt, bool]:
    return store.create_or_get(
        branch=branch,
        run_config_version=version,
        seeds=[1, 2],
        output_count=2,
        bindings=BINDINGS,
        launch=launcher,
    )


@pytest.fixture
def store(tmp_path: Path) -> AttemptStore:
    return AttemptStore(tmp_path / ".git")


def test_a_running_attempt_on_another_branch_does_not_block(store: AttemptStore) -> None:
    create(store, "v1", branch="integration")
    _, created = create(store, "v2", branch="other")
    assert created



def test_an_unknown_attempt_is_absent(store: AttemptStore) -> None:
    assert store.read("missing") is None
    assert store.read("../escape") is None
    assert store.read_image("missing", "output-1") is None


def test_a_corrupt_record_is_a_failure_not_an_absence(store: AttemptStore, tmp_path: Path) -> None:
    attempt, _ = create(store, "v1")
    record = tmp_path / ".git" / "trellis-studio" / "attempts" / attempt.attempt_id / "attempt.json"
    record.write_text("{not json")

    with pytest.raises(AttemptRecordInvalid):
        store.read(attempt.attempt_id)
    with pytest.raises(AttemptRecordInvalid):
        create(store, "v2")


def test_retained_image_bytes_round_trip_unknown_slots_are_absent_and_an_unsafe_slot_is_refused(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt, _ = create(store, "v1")
    content = b"\x89PNG\r\n\x1a\n\x00\xff"
    source = tmp_path / "engine.png"
    source.write_bytes(content)

    with pytest.raises(KeyError):
        store.retain(attempt.attempt_id, "e1", [OutputToRetain("../x", 1, {"likeness": 0.5}, source)])
    assert store.read(attempt.attempt_id) == attempt  # the refused retain left it running, with nothing recorded

    store.retain(attempt.attempt_id, "e1", [OutputToRetain("output-1", 1, {"likeness": 0.5}, source)])

    assert store.read_image(attempt.attempt_id, "output-1") == content
    assert store.read_image(attempt.attempt_id, "output-2") is None


def test_concurrent_retains_of_a_finishing_attempt_copy_once_and_leave_one_complete_record(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt, _ = create(store, "v1")
    source = tmp_path / "engine.png"
    source.write_bytes(b"png-bytes")
    outputs = [OutputToRetain("output-1", 1, {"likeness": 0.5}, source)]
    results: list[Attempt] = []

    def retain() -> None:
        results.append(store.retain(attempt.attempt_id, "e1", outputs))
        source.unlink(missing_ok=True)  # the engine directory may vanish once any reader has retained

    threads = [threading.Thread(target=retain) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 8
    assert {r.model_dump_json() for r in results} == {results[0].model_dump_json()}
    assert results[0].state is AttemptState.COMPLETE
    assert store.read_image(attempt.attempt_id, "output-1") == b"png-bytes"
    assert store.read(attempt.attempt_id) == results[0]
