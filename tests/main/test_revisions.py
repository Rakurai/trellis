"""Reading Main's revisions and viewing one as a location (slice #169, R8 and R9), through real routes and real Git. The
revisions are committed here with plain Git in the documented layout (`main_support.plumb_revision`), so the reader is
tested without the acceptance that writes them. No real render.
"""

import json
import shutil

import pytest
from httpx2 import Response

from baseline_support import SLOT, BaselineProject, SubstituteEngine, open_studio
from conftest import git
from main_support import (
    REVISION_RECORD,
    attempt_image,
    commit_on_main,
    error_of,
    evidence_document,
    finished_result,
    plumb_revision,
)
from substitute_engine import fake_png

REVISIONS = "/api/project/main/revisions"
LOCATION = "/api/project/location"


def main_of(studio_response: Response) -> dict[str, object]:
    main: dict[str, object] = studio_response.json()["project"]["main"]
    return main


def test_main_starts_with_zero_revisions_and_the_marker_commit_is_not_one(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        shown = studio.get("/api/studio")
        missing = studio.get(f"{REVISIONS}/1")
        moved = studio.put(LOCATION, json={"location": "main/revisions/1"})

    assert main_of(shown) == {"kind": "empty", "revision_count": 0}
    assert missing.status_code == 404
    kind, message = error_of(missing)
    assert kind == "revision_not_found" and message.endswith(".")
    assert (moved.status_code, error_of(moved)[0]) == (404, "location_not_found")


@pytest.mark.parametrize("number", ["0", "2", "abc", "-1", "01"])
def test_an_address_naming_no_revision_is_explained_in_words_and_never_recorded(
    baseline: BaselineProject, engine: SubstituteEngine, number: str
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        plumb_revision(baseline.path, number=1, attempt_id=attempt_id, version=version)

        read = studio.get(f"{REVISIONS}/{number}")
        moved = studio.put(LOCATION, json={"location": f"main/revisions/{number}"})

        assert (read.status_code, error_of(read)[0]) == (404, "revision_not_found")
        assert (moved.status_code, error_of(moved)[0]) == (404, "location_not_found")
        assert studio.get("/api/studio").json()["location"] == "integration"


def test_a_revision_reads_by_number_with_its_workflow_checks_source_and_outputs_and_main_reports_it(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        plumb_revision(baseline.path, number=1, attempt_id=attempt_id, version=version)
        commit_on_main(baseline.path)

        response = studio.get(f"{REVISIONS}/1")
        shown = studio.get("/api/studio")

        revision = response.json()
        assert response.status_code == 200
        assert revision["number"] == 1
        assert revision["run_config_version"] == version
        assert revision["evaluation_version"] == "ev-1"
        assert [node["type"] for node in revision["workflow"]["nodes"]] == ["LoadImage", "SaveImage"]
        assert revision["workflow"]["image_slots"] == [SLOT]
        assert revision["checks"] == evidence_document(attempt_id)["checks"]
        assert revision["source"] == {
            "attempt_id": attempt_id,
            "link": f"/results/{attempt_id}",
            "conversation_position": {"kind": "empty"},
        }
        (output,) = revision["outputs"]
        assert (output["slot_id"], output["status"], output["scores"]) == (
            "output-1",
            "scored",
            {"aesthetic": 0.8125, "adherence": 0.5},
        )
        assert output["checks"] == [{"name": "required.hat", "status": "failed", "reason": "No hat was visible."}]
        assert output["detections"] == {"hat": "absent"}
        assert studio.get(output["image"]["url"]).content == fake_png(1234)
        assert main_of(shown) == {"kind": "revisions", "revision_count": 1, "latest_revision": 1}
        assert studio.get(f"{REVISIONS}/2").status_code == 404


def test_a_revision_survives_the_engines_files_and_an_image_that_is_gone_reads_as_unavailable(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        (launch,) = engine.invocations()
        plumb_revision(baseline.path, number=1, attempt_id=attempt_id, version=version)
        shutil.rmtree(launch.run_dir)

        with_files_gone = studio.get(f"{REVISIONS}/1")
        attempt_image(baseline.path, attempt_id).unlink()
        without_image = studio.get(f"{REVISIONS}/1")

    assert with_files_gone.status_code == 200
    assert with_files_gone.json()["outputs"][0]["image"]["kind"] == "available"
    assert without_image.status_code == 200
    assert without_image.json()["outputs"][0]["image"] == {"kind": "unavailable"}
    assert without_image.json()["checks"] == with_files_gone.json()["checks"]
    assert without_image.json()["workflow"] == with_files_gone.json()["workflow"]


def test_viewing_a_revision_records_it_and_the_root_returns_to_it_after_a_restart_until_it_no_longer_resolves(
    baseline: BaselineProject, engine: SubstituteEngine
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        marker = git(baseline.path, "rev-parse", "refs/heads/main")
        plumb_revision(baseline.path, number=1, attempt_id=attempt_id, version=version)

        moved = studio.put(LOCATION, json={"location": "main/revisions/1"})

        assert moved.status_code == 200 and moved.json() == {"location": "main/revisions/1"}
        assert studio.get("/api/studio").json()["location"] == "main/revisions/1"
    stored = json.loads((baseline.path / ".git" / "trellis-studio" / "location.json").read_text())
    assert stored == {"format": 1, "location": "main/revisions/1"}
    with open_studio(baseline.path, engine) as reopened:
        assert reopened.get("/api/studio").json()["location"] == "main/revisions/1"
    git(baseline.path, "update-ref", "refs/heads/main", marker)
    with open_studio(baseline.path, engine) as reopened_without_it:
        assert reopened_without_it.get("/api/studio").json()["location"] == "integration"


@pytest.mark.parametrize("damage", ["not json at all", json.dumps({"format": 1, "number": "one"})])
def test_an_unreadable_revision_record_is_a_visible_failure_and_never_an_empty_main(
    baseline: BaselineProject, engine: SubstituteEngine, damage: str
) -> None:
    with open_studio(baseline.path, engine) as studio:
        version, attempt_id = finished_result(studio, baseline, engine)
        plumb_revision(baseline.path, number=1, attempt_id=attempt_id, version=version, record=damage.encode())

        shown = studio.get("/api/studio")
        read = studio.get(f"{REVISIONS}/1")

        assert shown.status_code == 200
        main = main_of(shown)
        assert main["kind"] == "unreadable" and str(main["message"]).endswith(".")
        assert (read.status_code, error_of(read)[0]) == (500, "main_unreadable")
        assert REVISION_RECORD in git(baseline.path, "ls-tree", "--name-only", "refs/heads/main").splitlines()
