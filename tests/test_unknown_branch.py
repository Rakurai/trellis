"""A branch Optimus does not know. Its history is answered as 404 `branch_not_found` in Optimus's words and the studio
reads `status` again, so the branch list the page re-reads no longer lists it (story criterion 10). Looking up a branch
the last `status` does not list reads `status` off the event loop, so the rest of the studio keeps answering."""

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from clo_support import FakeClo
from conftest import make_project
from contract_documents import branch_document, project_document
from studio_server import Studio

StartServer = Callable[..., Studio]


@pytest.mark.parametrize("code", ["NOT_FOUND", "BRANCH_NOT_FOUND"])
def test_history_for_a_branch_optimus_does_not_know_is_not_found_in_its_words_and_the_tree_is_read_again(
    code: str, start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    folder = make_project(tmp_path / "project")
    both = [branch_document("main", actions=("change", "integrate")), branch_document("gone")]
    errors = {
        "gone": {"code": code, "message": "Branch not found: gone"},
        "main": {"code": "FAILED", "message": "Node 7 ran out of memory"},
    }
    documents = {"branches": {"gone": [], "main": []}, "errors": errors}
    fake_clo.script(status=project_document(folder, both), documents=documents)
    studio = start_server(folder)
    assert [b["name"] for b in studio.http.get("/api/project/branches").json()["branches"]] == ["main", "gone"]
    fake_clo.script(status=project_document(folder, both[:1]), documents=documents)

    unknown = studio.http.get("/api/project/branches/gone/history")
    other = studio.http.get("/api/project/branches/main/history")
    listed = studio.http.get("/api/project/branches").json()

    error = unknown.json()["error"]
    assert (unknown.status_code, error["kind"], error["message"]) == (404, "branch_not_found", "Branch not found: gone")
    assert [branch["name"] for branch in listed["branches"]] == ["main"]
    assert len(fake_clo.calls("clo", "status")) == 2
    refused = other.json()["error"]
    assert (other.status_code, refused["kind"], refused["optimus"]["code"]) == (422, "record_refused", "FAILED")


def test_a_branch_lookup_that_reads_status_leaves_the_event_loop_free_to_answer(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    studio = start_server(make_project(tmp_path / "project"))
    base = str(studio.http.base_url)
    fake_clo.script(status_hold=True)
    answered: dict[str, Any] = {}

    def ask() -> None:
        with httpx.Client(base_url=base, trust_env=False, timeout=30) as client:
            answered["card"] = client.get("/api/project/branches/nowhere/card")

    lookup = threading.Thread(target=ask)
    lookup.start()
    try:
        fake_clo.wait_until_status_holding()
        meanwhile = httpx.get(f"{base}/api/studio", trust_env=False, timeout=5)
    finally:
        fake_clo.release_status()
        lookup.join(timeout=30)

    assert meanwhile.status_code == 200
    card = answered["card"]
    assert (card.status_code, card.json()["error"]["kind"]) == (404, "branch_not_found")
