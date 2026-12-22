"""Each output's image resolved through `clo evidence`: the path Optimus names is the only place read, an integrity
state is shown as Optimus reports it, and a card keeps its other evidence whatever happens to an image."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from clo_support import FakeClo
from conftest import make_project
from fake_agent import FakeAgent
from fake_clo import PNG
from studio_server import Studio

StartServer = Callable[..., Studio]

FIXTURES = Path(__file__).parent / "fixtures/caller"
CHANGE = "5c7e9a1b3d5f70829a4c6e8f0b2d4f6a8c0e1b3d"
LAST_TRY = "d3f5a7c9e1b3455d7f9b1d3f5a7c9e1b3c4e6a8c"
UNAVAILABLE = "The analyst endpoint returned no answer for this image."


def started(start_server: StartServer, tmp_path: Path) -> tuple[Studio, Path]:
    project = make_project(tmp_path / "project")
    return start_server(project, FakeAgent()), project


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def put_image(project: Path, relative: str) -> None:
    (project / relative).parent.mkdir(parents=True, exist_ok=True)
    (project / relative).write_bytes(PNG)


def image_path(commit: str, output_id: str) -> str:
    return f"/api/project/records/{commit}/outputs/{output_id}/image"


def evidence_requests(fake_clo: FakeClo) -> list[dict[str, Any]]:
    return [cast(dict[str, Any], call["request"]) for call in fake_clo.calls(command="evidence")]


def test_each_output_image_is_resolved_through_clo_evidence_by_the_identity_of_its_record(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, project = started(start_server, tmp_path)
    results = fixture("result-evidence.json")["results"]
    for result in results:
        put_image(project, result["path"])
    fake_clo.script(evidence={"results": results})

    detail = studio.http.get(f"/api/project/records/{CHANGE}").json()

    assert [(o["output_id"], o["image"]["status"]) for o in detail["outputs"]] == [
        ("output-1", "available"),
        ("output-2", "available"),
    ]
    (asked,) = evidence_requests(fake_clo)
    named = fixture("request-evidence.json")["references"]
    assert [reference["evidence"] for reference in asked["references"]] == [r["evidence"] for r in named]
    record = {"commit": CHANGE, "try_id": "try-3", "execution_id": "exec-7"}
    assert [reference["identity"] for reference in asked["references"]] == [
        {**record, "sample_id": "sample-2", "output_id": "output-1"},
        {**record, "sample_id": "sample-3", "output_id": "output-2"},
    ]
    fake_clo.script(evidence={"results": results[:1]})
    image = studio.http.get(detail["outputs"][0]["image"]["url"])
    assert (image.status_code, image.content, image.headers["content-type"]) == (200, PNG, "image/png")
    asked_again = evidence_requests(fake_clo)[1:]
    assert [[r["identity"]["output_id"] for r in request["references"]] for request in asked_again] == [["output-1"]]


@pytest.mark.parametrize("outcome", ["missing", "unreadable", "unsupported", "mismatched"])
def test_an_image_optimus_cannot_vouch_for_shows_its_state_and_the_card_keeps_its_other_evidence(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, outcome: str
) -> None:
    studio, project = started(start_server, tmp_path)
    put_image(project, "shelf/lighthouse.png")
    fake_clo.script(
        evidence={"output-1": {"outcome": "ok", "path": "shelf/lighthouse.png"}, "output-2": {"outcome": outcome}}
    )

    detail = studio.http.get(f"/api/project/records/{CHANGE}").json()

    first, second = (output["image"] for output in detail["outputs"])
    assert first["status"] == "available"
    assert (second["status"], second["outcome"]) == ("unavailable", outcome)
    assert "url" not in second
    answers = {(o["question_id"], o["subject"].get("output_id")): o for o in detail["observations"]}
    assert answers["q-subject-present", "output-1"]["value"] is False
    unanswered = answers["q-subject-present", "output-2"]
    assert (unanswered["availability"], unanswered["reason"]) == ("unavailable", UNAVAILABLE)
    assert detail["intervention"] and detail["diff"]["patch"] and detail["lesson"]
    assert studio.http.get(image_path(CHANGE, "output-1")).content == PNG
    gone = studio.http.get(image_path(CHANGE, "output-2"))
    assert (gone.status_code, gone.json()["error"]["kind"]) == (404, "output_not_found")


def test_a_card_whose_analysis_failed_still_shows_its_images_and_the_reason_with_no_zero(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, project = started(start_server, tmp_path)
    for name in ("one", "two"):
        put_image(project, f"shelf/{name}.png")
    record = fixture("record-change.json")
    record["measurement_status"] = "unscored"
    record["summaries"] = []
    record["lesson"] = None
    record["lesson_absent_reason"] = "No requested measurement succeeded."
    for observation in record["observations"]:
        observation.update(availability="unavailable", reason=UNAVAILABLE)
        observation.pop("value", None)
    fake_clo.script(
        show={CHANGE: {"record": record}},
        evidence={
            "output-1": {"outcome": "ok", "path": "shelf/one.png"},
            "output-2": {"outcome": "ok", "path": "shelf/two.png"},
        },
    )

    detail = studio.http.get(f"/api/project/records/{CHANGE}").json()

    assert [o["image"]["status"] for o in detail["outputs"]] == ["available", "available"]
    assert {(o["availability"], o["value"], o["reason"]) for o in detail["observations"]} == {
        ("unavailable", None, UNAVAILABLE)
    }
    assert (detail["measurement_status"], detail["summaries"], detail["lesson"]) == ("unscored", [], None)
    assert detail["lesson_absent_reason"] == "No requested measurement succeeded."
    assert detail["request"]["instruction"] and detail["diff"]["patch"]


def test_a_refused_evidence_request_leaves_every_image_unresolved_in_optimuss_words_and_the_card_readable(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, _ = started(start_server, tmp_path)
    fake_clo.script(
        evidence={
            "fail": {
                "code": "REVISION_NOT_FOUND",
                "category": "refusal",
                "stage": "project_state",
                "message": f"No record at {CHANGE} for this reference.",
                "guidance": "Name a commit Optimus wrote.",
            }
        }
    )

    detail = studio.http.get(f"/api/project/records/{CHANGE}").json()

    for output in detail["outputs"]:
        image = output["image"]
        assert image["status"] == "unresolved"
        assert image["message"] == f"No record at {CHANGE} for this reference."
        assert image["optimus"] == {
            "code": "REVISION_NOT_FOUND",
            "category": "refusal",
            "stage": "project_state",
            "guidance": "Name a commit Optimus wrote.",
        }
    assert detail["intervention"] and detail["lesson"] and len(detail["observations"]) > 1


@pytest.mark.parametrize("named", ["absolute", "escaping"])
def test_a_path_that_leaves_the_project_is_never_read_even_when_optimus_says_ok(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, named: str
) -> None:
    studio, _ = started(start_server, tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    path = str(outside) if named == "absolute" else "../outside.png"
    fake_clo.script(evidence={"output-1": {"outcome": "ok", "path": path}})

    refused = studio.http.get(image_path(CHANGE, "output-1"))

    assert (refused.status_code, refused.json()["error"]["kind"]) == (404, "output_not_found")


def test_an_exploration_tries_images_resolve_the_same_way_as_a_changes(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, project = started(start_server, tmp_path)
    put_image(project, "shelf/try-7.png")
    fake_clo.script(evidence={"output-1": {"outcome": "ok", "path": "shelf/try-7.png"}})

    detail = studio.http.get(f"/api/project/records/{LAST_TRY}").json()

    (output,) = detail["outputs"]
    assert output["image"]["status"] == "available"
    (asked,) = evidence_requests(fake_clo)
    identity = asked["references"][0]["identity"]
    assert (identity["commit"], identity["try_id"], identity["execution_id"]) == (LAST_TRY, "try-7", "exec-10")
    assert studio.http.get(output["image"]["url"]).content == PNG
    assert evidence_requests(fake_clo)[1:] == [asked]
