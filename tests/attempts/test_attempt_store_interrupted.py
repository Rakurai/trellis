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

from attempt_store_support import create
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
