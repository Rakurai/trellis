"""A launcher and bindings for tests that create attempts directly in the attempt store."""

from collections.abc import Callable
from datetime import UTC, datetime

from trellis_studio.attempt_store import Attempt, AttemptStore, Binding, EngineRun
from trellis_studio.conversation_position import EmptyPosition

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
        conversation_position=EmptyPosition(),
    )
