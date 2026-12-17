"""The agent asks for a reference or a retained output image by the identity the project recorded and receives the
stored bytes with their media type, through the SDK's own tool boundary and the studio's real stores. Synthetic images
only; no engine renders, no model is called.

`read_image` takes `{"reference_id", "attempt_id", "slot_id"}` (see `content_support`). A request names a reference or
an attempt's slot. The SDK rejects a request of the wrong shape with no image; the operation refuses in words a
request that fits the schema but does not name exactly one image.
"""

import base64
import json
import logging
import shutil
from pathlib import Path
from typing import Any

import pytest

from attempt_support import ATTEMPT, check, record_of
from baseline_support import (
    REFERENCE,
    REFERENCES,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    open_studio,
)
from content_support import attach_reference, conversing, described, image_blocks, run_to_the_end, text_blocks
from evidence_support import judged_attempt
from fake_agent import FakeAgent
from fork_support import edit_record, refs_of, snapshot
from substitute_engine import fake_png
from thread_support import PNG

FLOOR = check("floor", "aesthetic", {"kind": "score", "direction": "at_least", "value": 0.5})
SECRET = b"\x89PNG\r\n\x1a\nSECRET-OUTSIDE-9f2c"
OLDER_OUTPUT = {"slot_id", "index", "status", "scores", "detections", "identity"}
SAMPLES = {
    "image/png": PNG,
    "image/jpeg": b"\xff\xd8\xff\xe0" + bytes(range(256)) * 4,
    "image/gif": b"GIF89a" + bytes(range(256)),
    "image/webp": b"RIFF\x24\x00\x00\x00WEBPVP8 " + bytes(range(200)),
}


def reference(reference_id: str) -> dict[str, object]:
    return {"reference_id": reference_id, "attempt_id": None, "slot_id": None}


def output(attempt_id: str, slot_id: str = "output-1") -> dict[str, object]:
    return {"reference_id": None, "attempt_id": attempt_id, "slot_id": slot_id}


def retained_file(baseline: BaselineProject, attempt_id: str, slot_id: str = "output-1") -> Path:
    return record_of(baseline, attempt_id).parent / "outputs" / f"{slot_id}.png"


def stored_reference(baseline: BaselineProject, reference_id: str = REFERENCE) -> Path:
    return baseline.path / REFERENCES / reference_id / "media"


@pytest.mark.parametrize("media_type", list(SAMPLES))
def test_a_reference_arrives_as_its_exact_bytes_with_its_media_type_beside_a_light_description(
    baseline: BaselineProject, engine: SubstituteEngine, media_type: str
) -> None:
    content = SAMPLES[media_type]
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attached = attach_reference(studio, "the lighthouse outline", content, filename="Outline \u00e9 v2.img").json()

        crossed = reply.call_through_sdk("read_image", reference(attached["id"]))

    assert crossed.is_error is False
    (image,) = image_blocks(crossed)
    assert base64.b64decode(image.data) == content
    assert image.mime_type == media_type
    assert described(crossed) == {
        "kind": "image",
        "source": "reference",
        "reference_id": attached["id"],
        "media_type": media_type,
        "size_bytes": len(content),
    }
    assert len(text_blocks(crossed)) == 1


def test_a_retained_output_arrives_as_its_exact_bytes_even_after_a_restart_and_the_removal_of_engine_files(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    first_agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=first_agent) as first:
        conversing(first, first_agent)
        _, attempt_id = judged_attempt(first, baseline, engine)
    directory = record_of(baseline, attempt_id).parent
    shutil.rmtree(directory / "run")
    shutil.rmtree(directory / "target", ignore_errors=True)

    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        crossed = reply.call_through_sdk("read_image", output(attempt_id))

    assert crossed.is_error is False
    (image,) = image_blocks(crossed)
    assert base64.b64decode(image.data) == fake_png(1234, 0)
    assert image.mime_type == "image/png"
    assert described(crossed) == {
        "kind": "image",
        "source": "output",
        "attempt_id": attempt_id,
        "slot_id": "output-1",
        "media_type": "image/png",
        "size_bytes": len(fake_png(1234, 0)),
    }


def test_calls_that_ask_for_text_stay_light_however_large_the_images_are(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    large = SAMPLES["image/png"] + b"\x00" * 3_000_000
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attach_reference(studio, "a large reference", large)
        _, attempt_id = judged_attempt(studio, baseline, engine)

        listing = reply.call_through_sdk("list_references")
        result = reply.call_through_sdk("read_result", {"attempt_id": attempt_id})

    for crossed in (listing, result):
        assert image_blocks(crossed) == []
        assert len(text_blocks(crossed)) == 1 and len(text_blocks(crossed)[0].text) < 20_000


def test_a_retained_output_is_readable_without_a_score_a_judgment_or_acceptance(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        placeholder = run_to_the_end(studio, engine, baseline, baseline.commit())
        unjudged = run_to_the_end(
            studio,
            engine,
            baseline,
            baseline.commit(),
            outputs=[{"status": "evaluator_failed_with_image"}],
            aggregates={},
            evaluator_kind="pipeline",
        )
        served = {
            attempt: studio.get(f"{ATTEMPT}/{attempt}/outputs/output-1/image").content
            for attempt in (placeholder, unjudged)
        }

        reads = {attempt: reply.call_through_sdk("read_image", output(attempt)) for attempt in (placeholder, unjudged)}

    for attempt, crossed in reads.items():
        assert crossed.is_error is False, attempt
        (image,) = image_blocks(crossed)
        assert base64.b64decode(image.data) == served[attempt]
        assert served[attempt].startswith(b"\x89PNG")


def test_one_slot_without_an_image_is_unavailable_while_the_other_slots_of_the_attempt_read(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch, engine)
    version = baseline.commit(batch_config(FLOOR, seeds=(11, 22)))
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        attempt_id = run_to_the_end(
            studio, engine, baseline, version, outputs=[{"status": "render_failed"}, {}], evaluator_kind="pipeline"
        )
        served = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-2/image").content

        missing = reply.call("read_image", output(attempt_id, "output-1"))
        second = reply.call_through_sdk("read_image", output(attempt_id, "output-2"))
        status = reply.call("read_result", {"attempt_id": attempt_id}).content

    assert missing.refused is True and missing.content["reason"] == "unavailable"
    (image,) = image_blocks(second)
    assert base64.b64decode(image.data) == served
    slots: Any = status["result"]["outputs"]  # type: ignore[index]
    assert [slot["image"]["state"] for slot in slots] == ["unavailable", "available"]


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(reference("0" * 32), id="a reference that was never attached"),
        pytest.param(reference("../../PLANT-secret"), id="a reference id that is a path"),
        pytest.param(output("f" * 32), id="an attempt that was never recorded"),
        pytest.param(output("../PLANT-secret"), id="an attempt id that is a path"),
        pytest.param(output("PLANT-attempt"), id="an attempt id of the wrong shape"),
    ],
)
def test_an_identity_the_project_did_not_record_is_refused_without_reading_any_file(
    baseline: BaselineProject, engine: SubstituteEngine, arguments: dict[str, object]
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        crossed = reply.call_through_sdk("read_image", arguments)

    assert crossed.is_error is True and image_blocks(crossed) == []
    body = described(crossed)
    assert body["kind"] == "refused" and body["reason"] in ("not_found", "invalid_input")
    assert str(body["message"]).endswith(".") and "PLANT" not in json.dumps(body)


@pytest.mark.parametrize("slot", ["output-9", "../attempt", "output-1/../../attempt", "output-1.png", "", "Output 1"])
def test_a_slot_the_attempt_did_not_record_is_refused_and_no_other_file_is_read(
    baseline: BaselineProject, engine: SubstituteEngine, slot: str
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)

        crossed = reply.call_through_sdk("read_image", output(attempt_id, slot))

    assert crossed.is_error is True and image_blocks(crossed) == []
    assert described(crossed)["reason"] in ("not_found", "invalid_input")


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"reference_id": None, "attempt_id": None, "slot_id": None}, id="nothing named"),
        pytest.param({"reference_id": REFERENCE, "attempt_id": "a" * 32, "slot_id": "output-1"}, id="both kinds named"),
        pytest.param({"reference_id": None, "attempt_id": "a" * 32, "slot_id": None}, id="an attempt without a slot"),
        pytest.param({"reference_id": None, "attempt_id": None, "slot_id": "output-1"}, id="a slot without an attempt"),
        pytest.param({"reference_id": REFERENCE}, id="fields left out"),
    ],
)
def test_a_request_that_does_not_name_exactly_one_image_is_refused_in_words(
    baseline: BaselineProject, engine: SubstituteEngine, arguments: dict[str, object]
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        crossed = reply.call_through_sdk("read_image", arguments)

    assert crossed.is_error is True and image_blocks(crossed) == []
    assert described(crossed)["reason"] == "invalid_input"


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"reference_id": 7, "attempt_id": None, "slot_id": None}, id="an id of the wrong type"),
        pytest.param(reference(REFERENCE) | {"path": "/etc/passwd"}, id="a field the operation does not have"),
    ],
)
def test_the_sdk_rejects_a_request_of_the_wrong_shape_and_no_image_is_returned(
    baseline: BaselineProject, engine: SubstituteEngine, arguments: dict[str, object]
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)

        crossed = reply.call_through_sdk("read_image", arguments)

    assert crossed.is_error is True and image_blocks(crossed) == []


def test_an_attempt_answers_only_for_its_own_slots(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        _, single = judged_attempt(studio, baseline, engine)
        allow_outputs(2, monkeypatch, engine)
        wide = run_to_the_end(studio, engine, baseline, baseline.commit(batch_config(FLOOR, seeds=(11, 22))))

        of_single = reply.call("read_image", output(single, "output-2"))
        of_wide = reply.call("read_image", output(wide, "output-2"))

    assert of_single.refused is True and of_single.content["reason"] == "not_found"
    assert of_wide.refused is False


def test_a_reference_file_that_is_missing_changed_or_not_an_image_is_unavailable_and_other_references_still_read(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    baseline.add_reference("cd" * 16)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        file = stored_reference(baseline)
        original = file.read_bytes()
        outcomes: dict[str, Any] = {}

        file.write_bytes(original + b"extra bytes")
        outcomes["longer than recorded"] = reply.call("read_image", reference(REFERENCE))
        file.write_bytes(b"plain text, not an image at all, same size!!"[: len(original)].ljust(len(original), b"."))
        outcomes["not an image"] = reply.call("read_image", reference(REFERENCE))
        file.unlink()
        outcomes["missing"] = reply.call("read_image", reference(REFERENCE))
        file.mkdir()
        outcomes["a directory"] = reply.call("read_image", reference(REFERENCE))
        intact = reply.call("read_image", reference("cd" * 16))

    for name, result in outcomes.items():
        assert result.refused is True and result.content["reason"] == "unavailable", name
        assert str(baseline.path) not in json.dumps(result.content), name
    assert intact.refused is False


def test_a_reference_that_leaves_the_project_through_a_link_is_unavailable_and_its_target_is_never_read(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(SECRET)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        file = stored_reference(baseline)
        file.unlink()
        file.symlink_to(outside)

        crossed = reply.call_through_sdk("read_image", reference(REFERENCE))

    assert crossed.is_error is True and image_blocks(crossed) == []
    assert described(crossed)["reason"] == "unavailable"
    assert "SECRET-OUTSIDE" not in json.dumps([block.model_dump() for block in crossed.content])


def test_a_retained_image_that_is_missing_changed_or_linked_outside_the_project_is_unavailable(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.png"
    outside.write_bytes(SECRET)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)
        file = retained_file(baseline, attempt_id)
        original = file.read_bytes()
        outcomes: dict[str, Any] = {}

        file.write_bytes(original[:-1] + bytes([original[-1] ^ 0xFF]))
        outcomes["changed with the same size"] = reply.call("read_image", output(attempt_id))
        file.write_bytes(original + b"appended")
        outcomes["changed with another size"] = reply.call("read_image", output(attempt_id))
        file.unlink()
        file.symlink_to(outside)
        outcomes["linked outside the project"] = reply.call("read_image", output(attempt_id))
        linked = reply.call_through_sdk("read_image", output(attempt_id))
        file.unlink()
        outcomes["removed"] = reply.call("read_image", output(attempt_id))
        file.write_bytes(original)
        restored = reply.call("read_image", output(attempt_id))

    for name, result in outcomes.items():
        assert result.refused is True and result.content["reason"] == "unavailable", name
    assert restored.refused is False
    assert image_blocks(linked) == [] and "SECRET-OUTSIDE" not in json.dumps([b.model_dump() for b in linked.content])
    assert described(linked)["reason"] == "unavailable"


def test_a_record_written_before_digests_were_kept_still_serves_an_intact_png_and_refuses_anything_else(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    def as_written_before(record: dict[str, Any]) -> None:
        for item in record["result"]["outputs"]:
            for key in set(item) - OLDER_OUTPUT:
                del item[key]

    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        _, attempt_id = judged_attempt(studio, baseline, engine)
        edit_record(baseline, attempt_id, as_written_before)

        intact = reply.call_through_sdk("read_image", output(attempt_id))
        retained_file(baseline, attempt_id).write_bytes(b"not a png, whatever the record says")
        damaged = reply.call("read_image", output(attempt_id))

    (image,) = image_blocks(intact)
    assert base64.b64decode(image.data) == fake_png(1234, 0)
    assert damaged.refused is True and damaged.content["reason"] == "unavailable"


def test_reading_images_starts_no_run_and_changes_no_project_record(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        planted = attach_reference(studio, "the lighthouse outline", SAMPLES["image/png"], "PLANT-name.png")
        attached = planted.json()
        _, attempt_id = judged_attempt(studio, baseline, engine)
        launched = engine.launch_count()
        state = baseline.path / ".git" / "trellis-studio"
        before = (refs_of(baseline.path), snapshot(state / "attempts"), snapshot(state / "references"))

        reply.call_through_sdk("read_image", reference(attached["id"]))
        reply.call_through_sdk("read_image", output(attempt_id))
        reply.call_through_sdk("read_image", output(attempt_id, "output-7"))

        after = (refs_of(baseline.path), snapshot(state / "attempts"), snapshot(state / "references"))

    assert after == before
    assert engine.launch_count() == launched
    for payload in (fake_png(1234, 0).decode("latin-1"), base64.b64encode(fake_png(1234, 0)).decode(), "PLANT-name"):
        assert payload not in caplog.text
    assert any("read_image" in record.getMessage() for record in caplog.records)


def _references_of(baseline: BaselineProject) -> Path:
    return baseline.path / REFERENCES


def test_metadata_naming_another_reference_is_unavailable_and_the_neighbor_still_reads(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    neighbor = "cd" * 16
    baseline.add_reference(neighbor)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        metadata = _references_of(baseline) / REFERENCE / "reference.json"
        stored = json.loads(metadata.read_text())
        stored["reference"]["id"] = neighbor
        metadata.write_text(json.dumps(stored))

        mismatched = reply.call_through_sdk("read_image", reference(REFERENCE))
        valid = reply.call_through_sdk("read_image", reference(neighbor))

    assert mismatched.is_error is True and image_blocks(mismatched) == []
    assert described(mismatched)["reason"] == "unavailable"
    assert valid.is_error is False and len(image_blocks(valid)) == 1


@pytest.mark.parametrize("linked", ["root", "directory", "metadata"])
def test_a_linked_references_root_directory_or_metadata_is_unavailable_and_a_valid_neighbor_reads(
    baseline: BaselineProject, engine: SubstituteEngine, tmp_path: Path, linked: str
) -> None:
    neighbor = "cd" * 16
    baseline.add_reference(neighbor)
    outside = tmp_path / "outside"
    outside.mkdir()
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        reply = conversing(studio, agent)
        root = _references_of(baseline)
        target = root / REFERENCE
        if linked == "root":
            shutil.move(root, outside / "references")
            root.symlink_to(outside / "references")
        elif linked == "directory":
            shutil.move(target, outside / REFERENCE)
            target.symlink_to(outside / REFERENCE)
        else:
            shutil.move(target / "reference.json", outside / "reference.json")
            (target / "reference.json").symlink_to(outside / "reference.json")

        crossed = reply.call_through_sdk("read_image", reference(REFERENCE))
        neighbor_read = reply.call_through_sdk("read_image", reference(neighbor))

    assert crossed.is_error is True and image_blocks(crossed) == []
    assert described(crossed)["reason"] == "unavailable"
    assert str(tmp_path) not in json.dumps(described(crossed))
    assert neighbor_read.is_error is (linked == "root") and len(image_blocks(neighbor_read)) == (linked != "root")
