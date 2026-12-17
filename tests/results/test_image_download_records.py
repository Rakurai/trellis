"""A retained record is trusted only for the attempt that was asked for and for slots it names once (slice #266, R2):
a record naming another attempt, or two outputs under one slot, offers nothing for what is in doubt while the other
slots stay usable, and a requested slot the record does not name is never logged. A clean verdict is remembered by
content digest only, so a repeated listing does not inflate an image again and a changed file is judged afresh."""

import json
import logging
import shutil
from pathlib import Path

import pytest

from attempt_support import ATTEMPT, check, error_kind
from baseline_support import BaselineProject, SubstituteEngine, allow_outputs, batch_config, open_studio
from download_support import attempt_directory, downloads, finish_attempt, retained_file
from qualification_support import at_least
from substitute_engine import synthetic_png
from trellis_studio import retained_download
from trellis_studio.clean_png import is_clean_png


def two_slot_config() -> dict[str, object]:
    return batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22))


def test_a_record_that_names_another_attempt_offers_and_serves_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        copy = attempt_directory(baseline.path, attempt_id).with_name("copied-attempt")
        shutil.copytree(attempt_directory(baseline.path, attempt_id), copy)
        listing = studio.get(f"{ATTEMPT}/copied-attempt/downloads")
        direct = studio.get(f"{ATTEMPT}/copied-attempt/outputs/output-1/download")
        original = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")

    assert (listing.status_code, error_kind(listing)) == (404, "attempt_not_found")
    assert (direct.status_code, error_kind(direct)) == (404, "attempt_not_found")
    assert original.content == synthetic_png(1234, 0, "clean")


def test_a_slot_the_record_names_twice_is_unavailable_and_the_other_slot_downloads(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(outputs=[{"png": "clean"}, {"png": "clean"}])
    version = baseline.commit(two_slot_config())
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        record = attempt_directory(baseline.path, attempt_id) / "attempt.json"
        body = json.loads(record.read_text())
        body["result"]["outputs"].append(dict(body["result"]["outputs"][0]))
        record.write_text(json.dumps(body))
        listing = studio.get(f"{ATTEMPT}/{attempt_id}/downloads").json()["slots"]
        direct = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        neighbour = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-2/download")

    assert [(entry["slot_id"], entry["download"]["kind"]) for entry in listing] == [
        ("output-1", "unavailable"),
        ("output-2", "available"),
        ("output-1", "unavailable"),
    ]
    assert (direct.status_code, error_kind(direct)) == (422, "output_not_downloadable")
    assert neighbour.content == synthetic_png(11, 1, "clean")


def test_a_requested_slot_the_record_does_not_name_is_refused_and_not_logged(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    caplog.set_level(logging.DEBUG)
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        caplog.clear()
        direct = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/arbitrary-slot-7f3a/download")
        # The test client's own request line names the url; judge what the studio logs.
        logged = [r.getMessage() for r in caplog.records if r.name.startswith("trellis_studio")]

    assert logged
    assert (direct.status_code, error_kind(direct)) == (404, "output_not_found")
    assert not any("arbitrary-slot-7f3a" in text for text in logged)


def test_a_repeated_listing_judges_unchanged_bytes_once_and_a_changed_file_is_judged_afresh(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged: list[int] = []

    def counting(content: bytes) -> bool:
        judged.append(len(content))
        return is_clean_png(content)

    monkeypatch.setattr("trellis_studio.retained_download.is_clean_png", counting)
    monkeypatch.setattr(retained_download, "_verdicts", retained_download._Verdicts(8))
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        first = downloads(studio, attempt_id)["output-1"]
        second = downloads(studio, attempt_id)["output-1"]
        judged_for_listings = len(judged)
        file: Path = retained_file(baseline.path, attempt_id, "output-1")
        file.write_bytes(synthetic_png(1234, 0, "trailing"))
        as_changed = studio.get(first["url"])
        unlisted = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        after = downloads(studio, attempt_id)["output-1"]

    assert first == second and first["kind"] == "available"
    assert judged_for_listings == 1
    assert (as_changed.status_code, error_kind(as_changed)) == (409, "output_changed")
    assert (unlisted.status_code, error_kind(unlisted)) == (422, "output_not_downloadable")
    assert after == {"kind": "unavailable"}
