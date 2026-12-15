"""The attempt store records an interrupted attempt (slice #109, R3, R4, R7 as the store sees them).

The interface these tests fix, in the store module:

- `AttemptState.INTERRUPTED`, persisted as `interrupted`: a terminal state beside `running` and `complete`.
- `EngineRun.process_started_at`, a required aware instant: the operating system's start time of the engine process,
  kept with `process_id` so a later read can tell the engine from another process that reuses the number (A11).
- `AttemptStore.interrupt(attempt_id, evaluation_version, outputs, aggregates=None)`: takes the outputs of
  `retain` and does what it does, with the state `interrupted` in place of `complete`. Like `retain` it is one
  decision under the store's lock and returns a terminal attempt unchanged, so the first terminal outcome stands and an
  interrupted attempt is never completed or relaunched by a later call.
"""

from datetime import UTC, datetime
from pathlib import Path

from test_attempt_store import STARTED, create
from trellis_studio.attempt_store import (
    AttemptState,
    AttemptStore,
    OutputToRetain,
    SlotStatus,
    UnscoredOutputToRetain,
)


def outputs(tmp_path: Path) -> list[OutputToRetain | UnscoredOutputToRetain]:
    image = tmp_path / "engine.png"
    image.write_bytes(b"png-bytes")
    return [
        OutputToRetain("output-1", 1, {"likeness": 0.5}, image),
        UnscoredOutputToRetain("output-2", 2, SlotStatus.MISSING),
    ]


def test_the_engine_process_start_time_is_kept_with_the_attempt_across_a_reopen(tmp_path: Path) -> None:
    attempt, _ = create(AttemptStore(tmp_path / ".git"), "v1")

    stored = AttemptStore(tmp_path / ".git").read(attempt.attempt_id)

    assert stored is not None
    assert stored.engine.process_started_at == STARTED


def test_an_interrupted_attempt_keeps_its_finished_outputs_and_images_across_a_reopen(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    attempt, _ = create(store, "v1")

    returned = store.interrupt(attempt.attempt_id, "e1", outputs(tmp_path))

    stored = AttemptStore(tmp_path / ".git").read(attempt.attempt_id)
    assert stored == returned
    assert stored is not None and stored.result is not None
    assert stored.state is AttemptState.INTERRUPTED
    assert [(o.slot_id, o.status) for o in stored.result.outputs] == [
        ("output-1", SlotStatus.SCORED),
        ("output-2", SlotStatus.MISSING),
    ]
    assert stored.result.evaluation_version == "e1"
    assert store.read_image(attempt.attempt_id, "output-1") == b"png-bytes"
    assert store.read_image(attempt.attempt_id, "output-2") is None


def test_an_interrupted_attempt_no_longer_holds_the_branch_and_still_answers_for_its_version(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    first, _ = create(store, "v1")
    store.interrupt(first.attempt_id, "e1", outputs(tmp_path))

    second, created = create(store, "v2")
    again, created_again = create(store, "v1")

    assert created and second.attempt_id != first.attempt_id
    assert not created_again and again.attempt_id == first.attempt_id
    assert [a.attempt_id for a in store.active_on("integration")] == [second.attempt_id]


def test_the_first_terminal_outcome_stands(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    interrupted, _ = create(store, "v1")
    complete, _ = create(store, "v0", branch="other")
    first = store.interrupt(interrupted.attempt_id, "e1", outputs(tmp_path))
    done = store.retain(complete.attempt_id, "e1", outputs(tmp_path))

    assert store.retain(interrupted.attempt_id, "e2", []) == first
    assert store.interrupt(interrupted.attempt_id, "e2", []) == first
    assert store.interrupt(complete.attempt_id, "e2", []) == done
    assert first.state is AttemptState.INTERRUPTED and done.state is AttemptState.COMPLETE
    assert first.created_at.tzinfo is not None and first.created_at <= datetime.now(UTC)
