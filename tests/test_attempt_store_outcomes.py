"""The attempt store retains every slot's outcome, not only scored outputs (slice #96, R1, R3, R5).

The interface these tests fix: the closed vocabulary `SlotStatus` (`scored`, `render_failed`,
`evaluation_failed_with_image`, `evaluation_failed_without_image`, `missing`), declared once in the store module and
persisted by value; `UnscoredOutputToRetain(slot_id, index, status, source=None)` beside the existing
`OutputToRetain`, where `source` is the engine file to copy for `evaluation_failed_with_image` and is None for every
other unscored status; `AttemptStore.retain` accepting both kinds of output in slot order; and
`RetainedOutput.status` with `scores` None for an unscored slot, which is absence and not an empty score map. A record
written before this slice has no status and is read as `scored`. `read_image` already answers None for an image that
is not there, which is how the result view finds an image unavailable.
"""

import json
from pathlib import Path

from test_attempt_store_evidence import started
from trellis_studio.attempt_store import (
    AttemptStore,
    OutputToRetain,
    SlotStatus,
    UnscoredOutputToRetain,
)


def test_every_slot_is_retained_in_order_with_its_status_and_only_slots_with_an_image_have_one(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    attempt_id = started(store)
    for name in ("one", "three"):
        (tmp_path / f"{name}.png").write_bytes(name.encode())

    store.retain(
        attempt_id,
        "e1",
        [
            OutputToRetain("output-1", 1, {"a": 0.5}, tmp_path / "one.png"),
            UnscoredOutputToRetain("output-2", 2, SlotStatus.RENDER_FAILED),
            UnscoredOutputToRetain("output-3", 3, SlotStatus.EVALUATION_FAILED_WITH_IMAGE, tmp_path / "three.png"),
            UnscoredOutputToRetain("output-4", 4, SlotStatus.EVALUATION_FAILED_WITHOUT_IMAGE),
            UnscoredOutputToRetain("output-5", 5, SlotStatus.MISSING),
        ],
    )

    stored = AttemptStore(tmp_path / ".git").read(attempt_id)
    assert stored is not None
    assert stored.result is not None
    shown = [(o.slot_id, o.index, o.status, o.scores) for o in stored.result.outputs]
    assert shown == [
        ("output-1", 1, SlotStatus.SCORED, {"a": 0.5}),
        ("output-2", 2, SlotStatus.RENDER_FAILED, None),
        ("output-3", 3, SlotStatus.EVALUATION_FAILED_WITH_IMAGE, None),
        ("output-4", 4, SlotStatus.EVALUATION_FAILED_WITHOUT_IMAGE, None),
        ("output-5", 5, SlotStatus.MISSING, None),
    ]
    assert store.read_image(attempt_id, "output-1") == b"one"
    assert store.read_image(attempt_id, "output-3") == b"three"
    assert [store.read_image(attempt_id, slot) for slot in ("output-2", "output-4", "output-5")] == [None] * 3


def test_a_run_that_produced_nothing_is_retained_as_a_complete_attempt_of_missing_slots(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    attempt_id = started(store)

    store.retain(
        attempt_id,
        "e1",
        [UnscoredOutputToRetain(f"output-{n}", n, SlotStatus.MISSING) for n in (1, 2)],
    )

    stored = store.read(attempt_id)
    assert stored is not None
    assert stored.state == "complete"
    assert stored.result is not None
    assert [(o.slot_id, o.status) for o in stored.result.outputs] == [
        ("output-1", SlotStatus.MISSING),
        ("output-2", SlotStatus.MISSING),
    ]


def test_a_record_written_before_slot_statuses_existed_is_read_as_scored(tmp_path: Path) -> None:
    store = AttemptStore(tmp_path / ".git")
    attempt_id = started(store)
    (tmp_path / "one.png").write_bytes(b"png")
    store.retain(attempt_id, "e1", [OutputToRetain("output-1", 1, {"a": 0.5}, tmp_path / "one.png")])
    record = tmp_path / ".git" / "trellis-studio" / "attempts" / attempt_id / "attempt.json"
    body = json.loads(record.read_text())
    for output in body["result"]["outputs"]:
        del output["status"]
    record.write_text(json.dumps(body))

    stored = AttemptStore(tmp_path / ".git").read(attempt_id)

    assert stored is not None
    assert stored.result is not None
    assert [(o.status, o.scores) for o in stored.result.outputs] == [(SlotStatus.SCORED, {"a": 0.5})]
