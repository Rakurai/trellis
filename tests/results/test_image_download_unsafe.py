"""A retained image that is not a clean PNG is never offered for download (slice #266, R2), through the listing and
through a direct request, while viewing it and every other slot stay as they were.

Clean means the bytes are a well-formed PNG with only the chunks that describe the picture: a text, EXIF, private or
trailing byte can carry what the studio must not hand out, so any of them, a damaged chunk or a truncated file is
refused whole. The studio never strips them to return other bytes. The engine's text and host path ride in the unsafe
variants, so a leak shows as that text appearing anywhere the studio speaks.
"""

import logging

import pytest

from attempt_support import ATTEMPT, check, error_kind
from baseline_support import BaselineProject, SubstituteEngine, allow_outputs, batch_config, open_studio
from download_support import downloads, finish_attempt, retained_file
from qualification_support import at_least
from substitute_engine import synthetic_png

UNSAFE = ["text", "ztxt", "itxt", "exif", "private", "trailing", "bad_crc", "truncated", "signature_only"]
LEAKS = ("ENGINE-PNG-TEXT-5d2b", "/home/secret", "private-model")


@pytest.mark.parametrize("variant", UNSAFE)
def test_an_unsafe_image_offers_no_download_refuses_a_direct_request_and_leaks_nothing_while_its_neighbour_downloads(
    variant: str,
    baseline: BaselineProject,
    engine: SubstituteEngine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(outputs=[{"png": variant}, {"png": "clean"}])
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    caplog.set_level(logging.DEBUG)
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        before_view = studio.get(f"{ATTEMPT}/{attempt_id}")
        caplog.clear()  # opening, running and closing the project log its path by design; judge what the downloads log
        listing = studio.get(f"{ATTEMPT}/{attempt_id}/downloads")
        offered = {entry["slot_id"]: entry["download"] for entry in listing.json()["slots"]}
        direct = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        viewed = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/image")
        neighbour = studio.get(offered["output-2"]["url"])
        after_view = studio.get(f"{ATTEMPT}/{attempt_id}")
        logged = [record.getMessage() for record in caplog.records]

    assert offered["output-1"] == {"kind": "unavailable"}
    assert (direct.status_code, error_kind(direct)) == (422, "output_not_downloadable")
    assert neighbour.content == synthetic_png(11, 1, "clean")
    assert viewed.content == retained_file(baseline.path, attempt_id, "output-1").read_bytes()
    assert after_view.json() == before_view.json()
    assert after_view.json()["result"]["slots"][0]["image"]["kind"] == "available"
    spoken = [r.content.decode("latin-1") + str(dict(r.headers)) for r in (listing, direct, neighbour)]
    spoken += logged
    for leak in (*LEAKS, str(baseline.path)):
        assert not any(leak in text for text in spoken)


def test_a_clean_image_with_only_descriptive_chunks_is_not_mistaken_for_unsafe(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"png": "clean_color"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        offered = downloads(studio, attempt_id)["output-1"]
        saved = studio.get(offered["url"])

    assert offered["kind"] == "available"
    assert saved.content == synthetic_png(1234, 0, "clean_color")
