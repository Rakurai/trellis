"""The attempt store reads only what lies under the Git directory (slice #276, task #278, revision 1), against the store
alone with synthetic bytes.

The Git directory is the anchor. A link at `trellis-studio`, `attempts`, an attempt's directory or its `attempt.json` is
refused before any file outside is opened: reading an attempt or its image raises `AttemptRecordInvalid`. A link at an
attempt's `outputs` directory or at an image makes that slot unavailable. A slot is served only when the record states
it once and at the position its own index gives; a duplicated name or a mismatched index makes that slot unavailable and
leaves every other slot of the record readable.
"""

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
)

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-slot-bytes"


def retained(store: AttemptStore, tmp_path: Path, version: str = "v1") -> Attempt:
    attempt, _ = create(store, version)
    sources = []
    for number in (1, 2, 3):
        source = tmp_path / f"{version}-{number}.png"
        source.write_bytes(PNG + bytes([number]))
        sources.append(source)
    return store.retain(
        attempt.attempt_id,
        "e1",
        [OutputToRetain(f"output-{n}", n, {"likeness": 0.5}, source) for n, source in enumerate(sources, start=1)],
    )


def relocate(link: Path, elsewhere: Path) -> None:
    """Move the real directory out of the anchor and leave a link to it in its place."""
    link.rename(elsewhere)
    link.symlink_to(elsewhere, target_is_directory=True)


@pytest.fixture
def git(tmp_path: Path) -> Path:
    return tmp_path / "repo" / ".git"


@pytest.mark.parametrize("linked", ["trellis-studio", "trellis-studio/attempts"])
def test_a_store_directory_that_is_a_link_is_refused_before_any_record_or_image_outside_is_read(
    git: Path, tmp_path: Path, linked: str
) -> None:
    store = AttemptStore(git)
    attempt = retained(store, tmp_path)
    relocate(git / linked, tmp_path / "relocated")

    with pytest.raises(AttemptRecordInvalid):
        store.read(attempt.attempt_id)
    with pytest.raises(AttemptRecordInvalid):
        store.read_retained_image(attempt.attempt_id, "output-1")
    with pytest.raises(AttemptRecordInvalid):
        store.for_version("v1")
    with pytest.raises(AttemptRecordInvalid):
        store.read_image(attempt.attempt_id, "output-1")
    assert store.exists(attempt.attempt_id) is False


def test_an_attempt_directory_that_is_a_link_is_refused_and_a_sibling_attempt_still_reads(
    git: Path, tmp_path: Path
) -> None:
    store = AttemptStore(git)
    first = retained(store, tmp_path, "v1")
    second = retained(store, tmp_path, "v2")
    directory = store.run_directory(first.attempt_id).parent
    relocate(directory, tmp_path / "relocated-attempt")

    with pytest.raises(AttemptRecordInvalid):
        store.read_retained_image(first.attempt_id, "output-1")
    assert isinstance(store.read_retained_image(second.attempt_id, "output-1"), RetainedImage)


def test_an_attempt_record_that_is_a_link_is_refused_and_its_target_is_not_read(git: Path, tmp_path: Path) -> None:
    store = AttemptStore(git)
    attempt = retained(store, tmp_path)
    record = store.run_directory(attempt.attempt_id).parent / "attempt.json"
    outside = tmp_path / "outside.json"
    outside.write_text(record.read_text())
    record.unlink()
    record.symlink_to(outside)

    with pytest.raises(AttemptRecordInvalid):
        store.read(attempt.attempt_id)
    with pytest.raises(AttemptRecordInvalid):
        store.read_retained_image(attempt.attempt_id, "output-1")
    assert store.exists(attempt.attempt_id) is False


def test_an_outputs_directory_that_is_a_link_serves_no_slot_even_when_it_points_inside_the_attempt(
    git: Path, tmp_path: Path
) -> None:
    store = AttemptStore(git)
    attempt = retained(store, tmp_path)
    outputs = store.run_directory(attempt.attempt_id).parent / "outputs"
    relocate(outputs, outputs.parent / "moved-outputs")

    reopened = store.read(attempt.attempt_id)

    assert reopened is not None
    assert [store.read_retained_image(attempt.attempt_id, f"output-{n}") for n in (1, 2, 3)] == [
        RetainedUnavailable.UNAVAILABLE
    ] * 3
    assert store.readable_slots(reopened) == set()


def rewritten(store: AttemptStore, attempt: Attempt, change: Any) -> None:
    record = store.run_directory(attempt.attempt_id).parent / "attempt.json"
    document = json.loads(record.read_text())
    change(document["result"]["outputs"])
    record.write_text(json.dumps(document))


def test_a_slot_name_the_record_states_twice_serves_neither_statement_and_the_others_still_read(
    git: Path, tmp_path: Path
) -> None:
    store = AttemptStore(git)
    attempt = retained(store, tmp_path)
    rewritten(store, attempt, lambda outputs: outputs[1].update(slot_id="output-1"))
    reopened = store.read(attempt.attempt_id)

    assert reopened is not None
    assert store.read_retained_image(attempt.attempt_id, "output-1") is RetainedUnavailable.UNAVAILABLE
    assert store.read_retained_image(attempt.attempt_id, "output-2") is RetainedUnavailable.NO_SLOT
    assert isinstance(store.read_retained_image(attempt.attempt_id, "output-3"), RetainedImage)
    assert store.readable_slots(reopened) == {"output-3"}


def test_a_slot_whose_recorded_index_is_not_its_position_is_unavailable_and_the_others_still_read(
    git: Path, tmp_path: Path
) -> None:
    store = AttemptStore(git)
    attempt = retained(store, tmp_path)
    rewritten(store, attempt, lambda outputs: outputs[1].update(index=5))
    reopened = store.read(attempt.attempt_id)

    assert reopened is not None
    assert store.read_retained_image(attempt.attempt_id, "output-2") is RetainedUnavailable.UNAVAILABLE
    assert isinstance(store.read_retained_image(attempt.attempt_id, "output-1"), RetainedImage)
    assert isinstance(store.read_retained_image(attempt.attempt_id, "output-3"), RetainedImage)
    assert store.readable_slots(reopened) == {"output-1", "output-3"}
