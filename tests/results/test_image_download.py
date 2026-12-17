"""Saving one retained Studio image (slice #266, R1 and the direct-access half of R2), through real routes and real Git,
the engine a substitute process that retains structurally valid synthetic PNGs. The wire contract is in
`download_support`.

- R1: each clean retained image is offered under a safe filename and downloads as its exact bytes, from its own slot,
  with the engine's files gone and after the project is reopened. A failed evaluation that kept an image is offered too.
- R2: an output with no retained image, an unrecorded slot or a slot whose status keeps no image offers nothing. A file
  changed after the operator saw it is refused. A direct request is judged the same way, with or without the listed url.
"""

import shutil
from pathlib import Path

import pytest

from attempt_support import ATTEMPT, approve, check, error_kind
from baseline_support import BaselineProject, SubstituteEngine, allow_outputs, batch_config, open_studio
from download_support import (
    SAFE_FILENAME,
    as_archived_without_digests,
    attempt_directory,
    downloads,
    finish_attempt,
    retained_file,
)
from qualification_support import at_least
from substitute_engine import synthetic_png

SEEDS = (11, 22, 33)


def config() -> dict[str, object]:
    return batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=SEEDS)


def test_each_clean_retained_image_downloads_as_its_own_exact_bytes_after_reopening_without_the_engine_files(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch, engine)
    failed_with_image: dict[str, object] = {"status": "evaluator_failed_with_image", "png": "clean"}
    engine.report(outputs=[{"png": "clean"}, {"png": "clean_color"}, failed_with_image])
    version = baseline.commit(config())
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        (launch,) = engine.invocations()
    shutil.rmtree(launch.run_dir)

    with open_studio(baseline.path, engine) as reopened:
        offered = downloads(reopened, attempt_id)
        saved = {slot: reopened.get(entry["url"]) for slot, entry in offered.items()}

    assert list(offered) == ["output-1", "output-2", "output-3"]
    assert [entry["kind"] for entry in offered.values()] == ["available"] * 3
    expected = {
        "output-1": synthetic_png(11, 0, "clean"),
        "output-2": synthetic_png(11, 1, "clean_color"),
        "output-3": synthetic_png(11, 2, "clean"),
    }
    assert {slot: response.content for slot, response in saved.items()} == expected
    filenames = [entry["filename"] for entry in offered.values()]
    assert len(set(filenames)) == 3
    for slot, response in saved.items():
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert SAFE_FILENAME.fullmatch(offered[slot]["filename"])
        assert response.headers["content-disposition"].startswith("attachment")
        assert offered[slot]["filename"] in response.headers["content-disposition"]
        assert str(baseline.path) not in response.headers["content-disposition"]


def test_a_slot_that_kept_no_image_a_lost_file_or_an_unrecorded_slot_offers_nothing_and_the_others_stay_usable(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch, engine)
    engine.report(outputs=[{"png": "clean"}, {"status": "render_failed"}, {"png": "clean"}])
    version = baseline.commit(config())
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        base = f"{ATTEMPT}/{attempt_id}/outputs"
        # A leftover file under a slot whose record says it kept no image is not that slot's output.
        retained_file(baseline.path, attempt_id, "output-2").write_bytes(synthetic_png(99, 0, "clean"))
        retained_file(baseline.path, attempt_id, "output-9").write_bytes(synthetic_png(98, 0, "clean"))
        retained_file(baseline.path, attempt_id, "output-1").unlink()
        offered = downloads(studio, attempt_id)
        slots = ("output-1", "output-2", "output-9", "output-1.png")
        refused = {slot: studio.get(f"{base}/{slot}/download") for slot in slots}
        kept = studio.get(offered["output-3"]["url"])

    assert offered["output-1"] == {"kind": "unavailable"}
    assert offered["output-2"] == {"kind": "unavailable"}
    assert "output-9" not in offered
    assert offered["output-3"]["kind"] == "available"
    assert kept.content == synthetic_png(11, 2, "clean")
    assert [(slot, r.status_code, error_kind(r)) for slot, r in refused.items()] == [
        (slot, 404, "output_not_found") for slot in refused
    ]


def test_a_download_is_refused_for_an_attempt_that_is_unknown_or_has_no_result_yet(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = approve(studio, version).json()["attempt_id"]
        engine.await_launches(1)
        running = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        listing = studio.get(f"{ATTEMPT}/{attempt_id}/downloads")
        unknown = studio.get(f"{ATTEMPT}/{'0' * 32}/outputs/output-1/download")
        unknown_listing = studio.get(f"{ATTEMPT}/{'0' * 32}/downloads")
        engine.release_render()

    assert (running.status_code, error_kind(running)) == (404, "output_not_found")
    assert (listing.status_code, listing.json()) == (200, {"slots": []})
    assert (unknown.status_code, error_kind(unknown)) == (404, "attempt_not_found")
    assert (unknown_listing.status_code, error_kind(unknown_listing)) == (404, "attempt_not_found")


def test_a_direct_request_is_judged_by_the_file_alone_whether_or_not_it_carries_the_listed_digest(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        listed = downloads(studio, attempt_id)["output-1"]
        bare = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        listed_url = studio.get(listed["url"])
        wrong_digest = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download?sha256={'0' * 64}")

    assert bare.status_code == listed_url.status_code == 200
    assert bare.content == listed_url.content == synthetic_png(1234, 0, "clean")
    assert (wrong_digest.status_code, error_kind(wrong_digest)) == (409, "output_changed")


def test_a_file_changed_after_the_operator_saw_it_is_refused_and_a_fresh_listing_offers_what_it_now_holds(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    replacement = synthetic_png(77, 5, "clean")
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        as_archived_without_digests(baseline.path, attempt_id)
        seen = downloads(studio, attempt_id)["output-1"]
        retained_file(baseline.path, attempt_id, "output-1").write_bytes(replacement)
        stale = studio.get(seen["url"])
        fresh = downloads(studio, attempt_id)["output-1"]
        saved = studio.get(fresh["url"])

    assert seen["kind"] == "available"
    assert (stale.status_code, error_kind(stale)) == (409, "output_changed")
    assert stale.content != replacement
    assert fresh["url"] != seen["url"]
    assert saved.content == replacement


def test_an_attempt_whose_record_kept_no_digest_still_offers_its_clean_file(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        as_archived_without_digests(baseline.path, attempt_id)
        offered = downloads(studio, attempt_id)["output-1"]
        saved = studio.get(offered["url"])

    assert offered["kind"] == "available"
    assert saved.content == synthetic_png(1234, 0, "clean")


def test_a_file_that_is_not_the_one_the_attempt_retained_is_not_offered_even_when_it_is_a_clean_png(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(outputs=[{"png": "clean"}, {"png": "clean"}])
    version = baseline.commit(batch_config(check("floor", "aesthetic", at_least(0.5)), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        # Output 2's file now sits under output 1's name: valid, clean and not what the record kept for output 1.
        swapped = retained_file(baseline.path, attempt_id, "output-2").read_bytes()
        retained_file(baseline.path, attempt_id, "output-1").write_bytes(swapped)
        offered = downloads(studio, attempt_id)
        direct = studio.get(f"{ATTEMPT}/{attempt_id}/outputs/output-1/download")
        neighbour = studio.get(offered["output-2"]["url"])

    assert offered["output-1"] == {"kind": "unavailable"}
    assert (direct.status_code, error_kind(direct)) == (422, "output_not_downloadable")
    assert neighbour.content == synthetic_png(11, 1, "clean")


def test_only_a_recorded_slot_names_a_file_so_a_planted_file_or_a_traversing_id_reaches_nothing(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[{"png": "clean"}])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        planted: Path = attempt_directory(baseline.path, attempt_id) / "planted.png"
        planted.write_bytes(synthetic_png(5, 5, "clean"))
        routes = [
            f"{ATTEMPT}/{attempt_id}/outputs/planted/download",
            f"{ATTEMPT}/{attempt_id}/outputs/..%2Fplanted/download",
            f"{ATTEMPT}/{attempt_id}/outputs/%2e%2e/planted/download",
        ]
        responses = [studio.get(route) for route in routes]

    assert all(r.content != planted.read_bytes() for r in responses)
