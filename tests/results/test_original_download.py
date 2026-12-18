"""Saving one original retained Studio image, through real routes and real Git, the engine a
substitute process that retains synthetic PNGs carrying prompt and workflow text. The wire contract is in
`download_support`.

- Each retained image downloads as its exact bytes, text chunks included, from its own slot, after the project is
  reopened and the engine's files are gone, whether it was scored well, scored badly or failed evaluation, and
  whether or not anything was accepted. A neighbor with no image offers nothing and leaves the others usable. A record
  that kept no digest for its image offers nothing, whatever file is on disk.
- A file replaced after the operator saw the link is refused by the record's digest, and a reloaded view offers no
  image for it; a direct request meets the same project and file checks, and neither the view nor a download changes
  the project, starts a run or names a file from project data.
"""

import hashlib
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from attempt_support import ATTEMPT, approve, check, error_kind
from baseline_support import (
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    batch_config,
    open_studio,
    plumb,
)
from download_support import (
    SAFE_FILENAME,
    as_archived_without_digests,
    attempt_directory,
    finish_attempt,
    retained_file,
    slot_images,
    tree_state,
)
from substitute_engine import PROMPT_TEXT, WORKFLOW_TEXT, metadata_png

SEEDS = (11, 22, 33)
SCORED_BADLY: dict[str, object] = {"png": "metadata", "scores": {"aesthetic": 0.1, "adherence": 0.1}}
UNSCORED: dict[str, object] = {"png": "metadata", "status": "evaluator_failed_with_image"}


def config() -> dict[str, object]:
    return batch_config(check("floor", "aesthetic"), seeds=SEEDS)


def download_route(attempt_id: str, slot_id: str) -> str:
    return f"{ATTEMPT}/{attempt_id}/outputs/{slot_id}/download"


def test_each_retained_image_saves_as_its_exact_bytes_after_reopening_without_the_engine_files(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch, engine)
    engine.report(outputs=[SCORED_BADLY, UNSCORED, {"status": "render_failed"}])
    version = baseline.commit(config())
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        (launch,) = engine.invocations()
    shutil.rmtree(launch.run_dir)

    with open_studio(baseline.path, engine) as reopened:
        images = slot_images(reopened, attempt_id)
        saved = {slot: reopened.get(images[slot]["download"]["url"]) for slot in ("output-1", "output-2")}
        neighbor = reopened.get(download_route(attempt_id, "output-3"))
        view = reopened.get(f"{ATTEMPT}/{attempt_id}").json()

    slots = {slot["slot_id"]: slot for slot in view["result"]["slots"]}
    first, second = metadata_png(11, 0), metadata_png(11, 1)
    assert first != second
    for text in (PROMPT_TEXT, WORKFLOW_TEXT):
        assert text.encode() in first  # the fixture carries the embedded prompt and workflow text
    assert list(slots) == ["output-1", "output-2", "output-3"]
    assert slots["output-3"]["status"] == "render_failed"
    assert "image" not in slots["output-3"] and "download" not in slots["output-3"]
    assert [image["kind"] for image in images.values()] == ["available", "available"]
    assert {slot: response.content for slot, response in saved.items()} == {"output-1": first, "output-2": second}
    for slot, response in saved.items():
        download = images[slot]["download"]
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert response.headers["content-disposition"].startswith("attachment")
        assert download["filename"] in response.headers["content-disposition"]
        assert response.headers["cache-control"] == "no-store"
        assert SAFE_FILENAME.fullmatch(download["filename"])
        assert str(baseline.path) not in response.headers["content-disposition"]
        assert PROMPT_TEXT not in response.headers["content-disposition"]
    assert images["output-1"]["download"]["filename"] != images["output-2"]["download"]["filename"]
    assert (neighbor.status_code, error_kind(neighbor)) == (404, "output_not_found")


def test_the_listed_digest_is_the_measured_digest_of_the_bytes_a_download_serves(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[UNSCORED])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        download = slot_images(studio, attempt_id)["output-1"]["download"]
        listed = studio.get(download["url"])
        bare = studio.get(download_route(attempt_id, "output-1"))

    expected = metadata_png(1234, 0)
    assert download["sha256"] == hashlib.sha256(expected).hexdigest()
    assert download["url"].endswith(f"?sha256={download['sha256']}")
    assert listed.status_code == bare.status_code == 200
    assert listed.content == bare.content == expected


def test_a_stale_link_is_refused_when_the_file_was_replaced_and_a_fresh_view_offers_no_image(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[UNSCORED])
    version = baseline.commit()
    replacement = metadata_png(77, 5)
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        seen = slot_images(studio, attempt_id)["output-1"]["download"]
        retained_file(baseline.path, attempt_id, "output-1").write_bytes(replacement)
        stale = studio.get(seen["url"])
        fresh = slot_images(studio, attempt_id)["output-1"]

    assert (stale.status_code, error_kind(stale)) == (404, "output_not_found")
    assert stale.content != replacement and PROMPT_TEXT.encode() not in stale.content
    assert fresh["kind"] == "unavailable" and "download" not in fresh


def test_a_record_without_a_digest_offers_no_image_or_download_though_the_file_is_a_png(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[UNSCORED])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        as_archived_without_digests(baseline.path, attempt_id)
        image = slot_images(studio, attempt_id)["output-1"]
        refused = studio.get(download_route(attempt_id, "output-1"))

    assert retained_file(baseline.path, attempt_id, "output-1").read_bytes() == metadata_png(1234, 0)
    assert image["kind"] == "unavailable" and "download" not in image
    assert (refused.status_code, error_kind(refused)) == (404, "output_not_found")


def test_a_replaced_or_missing_file_is_refused_where_the_record_kept_a_digest_and_the_neighbor_still_saves(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(3, monkeypatch, engine)
    engine.report(outputs=[SCORED_BADLY, UNSCORED, SCORED_BADLY])
    version = baseline.commit(config())
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        link = studio.get(slot_images(studio, attempt_id)["output-1"]["download"]["url"])
        retained_file(baseline.path, attempt_id, "output-1").write_bytes(metadata_png(77, 5))
        retained_file(baseline.path, attempt_id, "output-2").unlink()
        outside = baseline.path.parent / "outside.png"
        outside.write_bytes(metadata_png(11, 2))
        retained_file(baseline.path, attempt_id, "output-3").unlink()
        retained_file(baseline.path, attempt_id, "output-3").symlink_to(outside)
        refused = {slot: studio.get(download_route(attempt_id, slot)) for slot in ("output-1", "output-2", "output-3")}
        images = slot_images(studio, attempt_id)

    assert link.status_code == 200
    assert [(r.status_code, error_kind(r)) for r in refused.values()] == [(404, "output_not_found")] * 3
    assert [image["kind"] for image in images.values()] == ["unavailable"] * 3


def test_a_direct_request_for_an_unknown_attempt_slot_or_unfinished_result_is_refused(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[UNSCORED])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        slots = ("output-9", "output-1.png", "%2e%2e")
        refused = [studio.get(download_route(attempt_id, slot)) for slot in slots]
        unknown = studio.get(download_route("0" * 32, "output-1"))
        escaping = [
            studio.get(download_route("..%2F..", "output-1")),
            studio.get(download_route(attempt_id, "..%2Fattempt")),
        ]

    assert [(r.status_code, error_kind(r)) for r in refused] == [(404, "output_not_found")] * len(slots)
    assert all(PROMPT_TEXT.encode() not in r.content for r in refused)
    assert (unknown.status_code, error_kind(unknown)) == (404, "attempt_not_found")
    for response in escaping:  # the router rejects an encoded slash before the API handler runs
        assert response.status_code == 404
        assert PROMPT_TEXT.encode() not in response.content and b"\x89PNG" not in response.content
        assert "content-disposition" not in response.headers


def test_a_direct_request_for_an_attempt_whose_record_is_not_its_own_is_an_ordinary_refusal(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[UNSCORED])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        record = attempt_directory(baseline.path, attempt_id) / "attempt.json"
        original = record.read_text()
        body = json.loads(original)
        body["attempt_id"] = "f" * 32
        record.write_text(json.dumps(body))  # the record names another attempt
        names_another = studio.get(download_route(attempt_id, "output-1"))
        record.unlink()
        copy = record.parent / "elsewhere.json"
        copy.write_text(original)
        record.symlink_to(copy)  # the record is replaced with a link
        linked = studio.get(download_route(attempt_id, "output-1"))

    for refused in (names_another, linked):
        assert (refused.status_code, error_kind(refused)) == (404, "output_not_found")
        assert b"\x89PNG" not in refused.content and "content-disposition" not in refused.headers


def test_a_direct_request_before_the_attempt_has_a_result_is_refused(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = str(approve(studio, version).json()["attempt_id"])
        engine.await_launches(1)
        running = studio.get(download_route(attempt_id, "output-1"))
        engine.release_render()

    assert (running.status_code, error_kind(running)) == (404, "output_not_found")


def test_viewing_and_saving_leave_the_project_its_refs_and_selection_unchanged_and_start_nothing(
    baseline: BaselineProject, engine: SubstituteEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow_outputs(2, monkeypatch, engine)
    engine.report(outputs=[SCORED_BADLY, UNSCORED])
    version = baseline.commit(batch_config(check("floor", "aesthetic"), seeds=(11, 22)))
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        images = slot_images(studio, attempt_id)  # the view settles whatever it records on first reading
        launches = engine.launch_count()
        before, refs = tree_state(baseline.path), plumb(baseline.path, "for-each-ref")
        head = plumb(baseline.path, "rev-parse", "HEAD")

        saved = [studio.get(images[slot]["download"]["url"]) for slot in images]
        refused = studio.get(f"{download_route(attempt_id, 'output-1')}?sha256={'0' * 64}")
        view = studio.get(f"{ATTEMPT}/{attempt_id}")

        after, refs_after = tree_state(baseline.path), plumb(baseline.path, "for-each-ref")
        head_after = plumb(baseline.path, "rev-parse", "HEAD")

    assert [r.status_code for r in saved] == [200, 200]
    assert refused.status_code == 409
    assert view.status_code == 200
    assert after == before
    assert (refs_after, head_after) == (refs, head)
    assert engine.launch_count() == launches


def test_the_download_filename_comes_from_the_studio_not_from_the_project(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    engine.report(outputs=[UNSCORED])
    version = baseline.commit()
    with open_studio(baseline.path, engine) as studio:
        attempt_id = finish_attempt(studio, engine, version)
        download = slot_images(studio, attempt_id)["output-1"]["download"]
        response = studio.get(download["url"])

    spoken = download["filename"] + response.headers["content-disposition"]
    assert SAFE_FILENAME.fullmatch(download["filename"])
    for project_data in (baseline.path.name, str(baseline.path), "ComfyUI_00001_", "SYNTHETIC-PROMPT"):
        assert project_data not in spoken


def test_a_direct_request_with_no_project_open_is_refused(client: TestClient) -> None:
    refused = client.get(download_route("0" * 32, "output-1"))

    assert (refused.status_code, error_kind(refused)) == (409, "no_project_open")
