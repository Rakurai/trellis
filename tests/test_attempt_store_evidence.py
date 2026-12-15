"""The attempt store retains detections and aggregates beside the scores (slice #86, R1, R3, R4).

The interface these tests fix: `OutputToRetain(slot_id, index, scores, source, detections=None)` where `detections` is
None or a sequence of `RetainedDetection(element, evidence)`, `AttemptStore.retain(attempt_id, evaluation_version,
outputs, aggregates=None)`, and the stored `RetainedOutput.detections` and `RetainedResult.aggregates` carrying them
back. None is no evidence of that kind and an empty sequence is a report that nothing was found; neither becomes the
other.
"""

from datetime import UTC, datetime
from pathlib import Path

from trellis_studio.attempt_store import (
    AttemptStore,
    Binding,
    EngineRun,
    OutputToRetain,
    RetainedDetection,
)


def started(store: AttemptStore) -> str:
    attempt, _ = store.create_or_get(
        branch="integration",
        run_config_version="v1",
        seeds=[1, 2],
        output_count=2,
        bindings=[Binding(slot="face", reference="ref-1", purpose="identity")],
        launch=lambda attempt_id: EngineRun(
            run_id=attempt_id,
            run_directory="/runs/x",
            process_id=1,
            process_started_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
    )
    return attempt.attempt_id


def test_detections_and_aggregates_survive_a_reopen_and_none_stays_distinct_from_nothing_found(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    attempt_id = started(store)
    for name in ("one", "two", "three"):
        (tmp_path / f"{name}.png").write_bytes(b"png")
    outputs = [
        OutputToRetain("output-1", 1, {"a": 0.5}, tmp_path / "one.png", (RetainedDetection("watermark", "region-3"),)),
        OutputToRetain("output-2", 2, {"a": 0.5}, tmp_path / "two.png", ()),
        OutputToRetain("output-3", 3, {"a": 0.5}, tmp_path / "three.png"),
    ]

    store.retain(attempt_id, "e1", outputs, aggregates={"a": 0.5})

    stored = AttemptStore(tmp_path / ".git").read(attempt_id)
    assert stored is not None
    assert stored.result is not None
    one, two, three = stored.result.outputs
    assert one.detections is not None
    assert [(d.element, d.evidence) for d in one.detections] == [("watermark", "region-3")]
    assert two.detections == []
    assert three.detections is None
    assert stored.result.aggregates == {"a": 0.5}


def test_a_result_retained_without_aggregates_has_none_not_an_empty_report(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    attempt_id = started(store)
    (tmp_path / "one.png").write_bytes(b"png")

    store.retain(attempt_id, "e1", [OutputToRetain("output-1", 1, {"a": 0.5}, tmp_path / "one.png")])

    stored = store.read(attempt_id)
    assert stored is not None
    assert stored.result is not None
    assert stored.result.aggregates is None
