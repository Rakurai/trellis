"""A refusal or error from `clo history` or `clo show` reaches the client with Optimus's category and code and its own
words, under the status its category implies."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from clo_support import FakeClo
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]

FIXTURES = Path(__file__).parent / "fixtures/caller"
CHANGE = "5c7e9a1b3d5f70829a4c6e8f0b2d4f6a8c0e1b3d"
KEPT = ("code", "category", "stage", "message", "guidance", "details", "last_durable")


def contract_error(name: str, **changed: object) -> dict[str, Any]:
    """An error document of Optimus's fixtures, with some keys replaced, as a `fail` the fake `clo` prints."""
    document = json.loads((FIXTURES / name).read_text())
    return {**{key: document[key] for key in KEPT if key in document}, **changed}


def started(start_server: StartServer, tmp_path: Path) -> Studio:
    return start_server(make_project(tmp_path / "project"), FakeAgent())


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (contract_error("error-target-moved.json"), 422),
        (contract_error("error-change-abandoned.json"), 422),
        (contract_error("error-target-moved.json", code="INFRASTRUCTURE_UNAVAILABLE", category="halt"), 502),
        (contract_error("error-target-moved.json", code="INTERRUPTED", category="interruption"), 503),
        (contract_error("error-target-moved.json", category="a category Optimus adds later"), 502),
    ],
    ids=["refusal", "abandonment", "halt", "interruption", "unknown"],
)
def test_a_refusal_shows_optimuss_category_and_code_and_the_status_its_category_implies(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, failure: dict[str, Any], status: int
) -> None:
    studio = started(start_server, tmp_path)
    fake_clo.script(show={CHANGE: {"record": {"fail": failure}}})

    refused = studio.http.get(f"/api/project/records/{CHANGE}")

    assert refused.status_code == status
    assert refused.json()["error"] == {
        "kind": "record_refused",
        "message": failure["message"],
        "optimus": {
            "code": failure["code"],
            "category": failure["category"],
            "stage": failure["stage"],
            "guidance": failure["guidance"],
        },
    }


def test_a_history_and_an_exploration_refusal_carry_the_same_words_and_the_other_reads_are_unaffected(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio = started(start_server, tmp_path)
    failure = contract_error("error-target-moved.json", code="BRANCH_NOT_FOUND", message="No branch main here.")
    fake_clo.script(history={"fail": failure}, show={"opt-4": {"record": {"fail": failure}}})

    page = studio.http.get("/api/project/branches/main/records")
    exploration = studio.http.get("/api/project/explorations/opt-4")
    detail = studio.http.get(f"/api/project/records/{CHANGE}")

    for refused in (page, exploration):
        assert refused.status_code == 422
        assert refused.json()["error"]["message"] == "No branch main here."
        assert refused.json()["error"]["optimus"]["code"] == "BRANCH_NOT_FOUND"
    assert detail.status_code == 200
