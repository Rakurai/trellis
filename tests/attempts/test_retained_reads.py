"""The retained read every consumer of an attempt's output image shares (slice #276, task #278), against the attempt
store alone with synthetic bytes.

`AttemptStore.read_retained_image(attempt_id, slot_id)` answers a `RetainedImage` (`content`, `sha256`, `media_type`)
or a `RetainedUnavailable`: `NO_ATTEMPT` for an attempt the project did not record, `NO_SLOT` for a slot the attempt
did not record, and `UNAVAILABLE` for a recorded slot whose image is not there to be trusted.
`readable_slots(attempt)` names the slots that would answer an image. `retain` keeps the digest of each image it
copies on the slot's record.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from attempt_store_support import create
from trellis_studio.attempt_store import (
    Attempt,
    AttemptRecordInvalid,
    AttemptStore,
    OutputToRetain,
    RetainedImage,
    RetainedUnavailable,
    SlotStatus,
    UnscoredOutputToRetain,
)
from trellis_studio.recorded_evidence import RecordedCheck

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-slot-bytes"
OTHER_PNG = b"\x89PNG\r\n\x1a\n" + b"another-slots-bytes"


@pytest.fixture
def store(tmp_path: Path) -> AttemptStore:
    return AttemptStore(tmp_path / ".git")


def directory_of(store: AttemptStore, attempt: Attempt) -> Path:
    return store.run_directory(attempt.attempt_id).parent


def retained(store: AttemptStore, tmp_path: Path, version: str = "v1") -> Attempt:
    attempt, _ = create(store, version)
    source, second = tmp_path / f"{version}-1.png", tmp_path / f"{version}-2.png"
    source.write_bytes(PNG)
    second.write_bytes(OTHER_PNG)
    return store.retain(
        attempt.attempt_id,
        "e1",
        [
            OutputToRetain("output-1", 1, {"likeness": 0.5}, source),
            UnscoredOutputToRetain("output-2", 2, SlotStatus.EVALUATION_FAILED_WITH_IMAGE, second),
        ],
    )


def rewritten(store: AttemptStore, attempt: Attempt, change: Any) -> None:
    record = directory_of(store, attempt) / "attempt.json"
    document = json.loads(record.read_text())
    change(document)
    record.write_text(json.dumps(document))


def test_a_retained_image_is_read_with_the_digest_kept_when_it_was_copied(store: AttemptStore, tmp_path: Path) -> None:
    attempt = retained(store, tmp_path)

    image = store.read_retained_image(attempt.attempt_id, "output-1")

    assert isinstance(image, RetainedImage)
    assert (image.content, image.media_type) == (PNG, "image/png")
    kept = store.read(attempt.attempt_id)
    assert kept is not None and kept.result is not None
    digests = [hashlib.sha256(PNG).hexdigest(), hashlib.sha256(OTHER_PNG).hexdigest()]
    assert image.sha256 == digests[0]
    assert [o.sha256 for o in kept.result.outputs] == digests
    assert store.readable_slots(kept) == {"output-1", "output-2"}


def test_a_slot_without_an_image_or_the_attempt_did_not_record_is_told_apart(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt, _ = create(store, "v1")
    store.retain(
        attempt.attempt_id,
        "e1",
        [
            UnscoredOutputToRetain("output-1", 1, SlotStatus.RENDER_FAILED),
            UnscoredOutputToRetain("output-2", 2, SlotStatus.MISSING),
        ],
    )

    assert store.read_retained_image(attempt.attempt_id, "output-1") is RetainedUnavailable.UNAVAILABLE
    assert store.read_retained_image(attempt.attempt_id, "output-2") is RetainedUnavailable.UNAVAILABLE
    assert store.read_retained_image(attempt.attempt_id, "output-3") is RetainedUnavailable.NO_SLOT
    assert store.read_retained_image(attempt.attempt_id, "../attempt") is RetainedUnavailable.NO_SLOT
    assert store.read_retained_image("f" * 32, "output-1") is RetainedUnavailable.NO_ATTEMPT
    assert store.read_retained_image("../escape", "output-1") is RetainedUnavailable.NO_ATTEMPT
    running, _ = create(store, "v2", branch="other")
    assert store.read_retained_image(running.attempt_id, "output-1") is RetainedUnavailable.NO_SLOT


def test_an_image_that_changed_vanished_or_became_a_directory_is_unavailable_and_the_other_slot_still_reads(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt = retained(store, tmp_path)
    file = directory_of(store, attempt) / "outputs" / "output-1.png"

    file.write_bytes(PNG[:-1] + b"!")
    changed = store.read_retained_image(attempt.attempt_id, "output-1")
    file.unlink()
    removed = store.read_retained_image(attempt.attempt_id, "output-1")
    file.mkdir()
    directory = store.read_retained_image(attempt.attempt_id, "output-1")

    assert changed is removed is directory is RetainedUnavailable.UNAVAILABLE
    assert isinstance(store.read_retained_image(attempt.attempt_id, "output-2"), RetainedImage)


def test_a_slot_whose_file_is_a_link_to_another_file_is_unavailable_even_inside_the_attempt(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt = retained(store, tmp_path)
    outputs = directory_of(store, attempt) / "outputs"
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    (outputs / "output-1.png").unlink()
    (outputs / "output-1.png").symlink_to(outside)
    (outputs / "output-2.png").unlink()
    (outputs / "output-2.png").symlink_to(outputs / "output-1.png")

    assert store.read_retained_image(attempt.attempt_id, "output-1") is RetainedUnavailable.UNAVAILABLE
    assert store.read_retained_image(attempt.attempt_id, "output-2") is RetainedUnavailable.UNAVAILABLE
    reopened = store.read(attempt.attempt_id)
    assert reopened is not None
    assert store.readable_slots(reopened) == set()


def test_an_outputs_directory_that_is_a_link_outside_the_attempt_serves_nothing(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt = retained(store, tmp_path)
    outputs = directory_of(store, attempt) / "outputs"
    elsewhere = tmp_path / "elsewhere"
    outputs.rename(elsewhere)
    outputs.symlink_to(elsewhere, target_is_directory=True)

    assert store.read_retained_image(attempt.attempt_id, "output-1") is RetainedUnavailable.UNAVAILABLE


def test_a_record_kept_in_another_attempts_directory_is_a_failure_and_never_reads_that_attempts_files(
    store: AttemptStore, tmp_path: Path
) -> None:
    first = retained(store, tmp_path, "v1")
    second, _ = create(store, "v2", branch="other")
    record = directory_of(store, second) / "attempt.json"
    record.write_text((directory_of(store, first) / "attempt.json").read_text())

    with pytest.raises(AttemptRecordInvalid):
        store.read_retained_image(second.attempt_id, "output-1")


def test_a_record_without_digests_serves_a_png_and_refuses_any_other_bytes(store: AttemptStore, tmp_path: Path) -> None:
    attempt = retained(store, tmp_path)

    def as_written_before(document: dict[str, Any]) -> None:
        for output in document["result"]["outputs"]:
            output.pop("sha256", None)
            output.pop("checks", None)
        for key in ("checks", "error_details"):
            document["result"].pop(key, None)

    rewritten(store, attempt, as_written_before)
    reopened = store.read(attempt.attempt_id)
    assert reopened is not None and reopened.result is not None
    assert [(o.sha256, o.checks) for o in reopened.result.outputs] == [(None, None), (None, None)]
    assert (reopened.result.checks, reopened.result.error_details) == (None, None)
    assert isinstance(store.read_retained_image(attempt.attempt_id, "output-1"), RetainedImage)

    (directory_of(store, attempt) / "outputs" / "output-1.png").write_bytes(b"not a png")

    assert store.read_retained_image(attempt.attempt_id, "output-1") is RetainedUnavailable.UNAVAILABLE


def test_reading_writes_nothing_and_adds_no_digest_to_a_record_that_has_none(
    store: AttemptStore, tmp_path: Path
) -> None:
    attempt = retained(store, tmp_path)
    rewritten(store, attempt, lambda d: [o.pop("sha256") for o in d["result"]["outputs"]])
    root = directory_of(store, attempt)
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file()}

    store.read_retained_image(attempt.attempt_id, "output-1")
    reopened = store.read(attempt.attempt_id)
    assert reopened is not None
    store.readable_slots(reopened)

    after = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file()}
    assert after == before


def test_a_slot_keeps_the_checks_the_engine_recorded_for_it(store: AttemptStore, tmp_path: Path) -> None:
    attempt, _ = create(store, "v1")
    checks = (RecordedCheck(name="sharp", status="unverified", reason="analyst_not_configured"),)
    store.retain(
        attempt.attempt_id,
        "e1",
        [
            UnscoredOutputToRetain("output-1", 1, SlotStatus.RENDER_FAILED, checks=checks),
            UnscoredOutputToRetain("output-2", 2, SlotStatus.MISSING),
        ],
    )

    kept = store.read(attempt.attempt_id)

    assert kept is not None and kept.result is not None
    assert [o.checks for o in kept.result.outputs] == [list(checks), None]
