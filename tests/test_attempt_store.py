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
    BranchHasActiveAttempt,
    EngineRun,
    OutputToRetain,
    RetainedOutput,
    RetainedResult,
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


def test_the_same_version_returns_the_first_attempt_and_launches_once(store: AttemptStore) -> None:
    launches: list[str] = []

    def counting(attempt_id: str) -> EngineRun:
        launches.append(attempt_id)
        return launch(attempt_id)

    first, created = create(store, "v1", launcher=counting)
    second, created_again = create(store, "v1", launcher=counting)

    assert (created, created_again) == (True, False)
    assert second == first
    assert launches == [first.attempt_id]
    assert first.state is AttemptState.RUNNING
    assert first.created_at.tzinfo is not None


def test_simultaneous_callers_for_one_version_get_one_attempt(store: AttemptStore) -> None:
    ids: list[str] = []
    launches: list[str] = []
    barrier = threading.Barrier(8)

    def counting(attempt_id: str) -> EngineRun:
        launches.append(attempt_id)
        return launch(attempt_id)

    def approve() -> None:
        barrier.wait()
        ids.append(create(store, "v1", launcher=counting)[0].attempt_id)

    threads = [threading.Thread(target=approve) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(set(ids)) == 1 and len(ids) == 8
    assert len(launches) == 1


def test_the_attempt_is_found_again_after_the_store_is_reopened(tmp_path: Path) -> None:
    first, _ = create(AttemptStore(tmp_path / ".git"), "v1")
    reopened = AttemptStore(tmp_path / ".git")

    again, created = create(reopened, "v1")

    assert not created
    assert again == first
    assert reopened.read(first.attempt_id) == first
    assert reopened.for_version("v1") == [first]
    assert first.bindings == BINDINGS and first.seeds == [1, 2] and first.engine.process_id == 4242


def test_another_version_is_refused_while_running_and_allowed_once_complete(store: AttemptStore) -> None:
    first, _ = create(store, "v1")

    with pytest.raises(BranchHasActiveAttempt) as refused:
        create(store, "v2")
    assert refused.value.active.attempt_id == first.attempt_id
    assert store.for_version("v2") == []

    store.retain(first.attempt_id, "e1", [])
    second, created = create(store, "v2")

    assert created and second.attempt_id != first.attempt_id


def test_a_running_attempt_on_another_branch_does_not_block(store: AttemptStore) -> None:
    create(store, "v1", branch="integration")
    _, created = create(store, "v2", branch="other")
    assert created


def test_an_older_version_still_returns_its_attempt_after_a_newer_one_exists(store: AttemptStore) -> None:
    first, _ = create(store, "v1")
    store.retain(first.attempt_id, "e1", [])
    create(store, "v2")

    again, created = create(store, "v1")

    assert not created and again.attempt_id == first.attempt_id


def test_a_failed_launch_leaves_no_active_attempt(store: AttemptStore) -> None:
    def failing(attempt_id: str) -> EngineRun:
        raise OSError("no engine")

    with pytest.raises(OSError):
        create(store, "v1", launcher=failing)

    assert store.for_version("v1") == []
    _, created = create(store, "v1")
    assert created


def test_completion_retains_the_result_and_the_creation_time_across_reopen(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git", clock=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    attempt, _ = create(store, "v1")
    source = tmp_path / "engine.png"
    source.write_bytes(b"png-bytes")

    store.retain(attempt.attempt_id, "e1", [OutputToRetain("output-1", 1, {"likeness": 0.5}, source)])

    stored = AttemptStore(tmp_path / ".git").read(attempt.attempt_id)
    assert stored is not None
    assert stored.state is AttemptState.COMPLETE
    assert stored.result == RetainedResult(
        evaluation_version="e1", outputs=[RetainedOutput(slot_id="output-1", index=1, scores={"likeness": 0.5})]
    )
    assert stored.created_at == datetime(2026, 1, 1, tzinfo=UTC)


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
