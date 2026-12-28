"""Iterations and explorations read from the caller contract's documents, served by the fake `clo` (AC1, AC2, AC8).

`GET /api/project/branches/{branch}/history?page=N` returns `{branch, page, next_page, items}`: each item is the
Iteration or Exploration document Optimus supplied, in its order. A document that breaks the contract fails the read
with its cause (AC17). `GET /api/project/items/{id}` returns one document.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from clo_support import FakeClo
from conftest import git, make_project
from contract_documents import World, same, script, worked_iteration
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]
MAIN = "/api/project/branches/main/history"


def serving(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, items: list[dict[str, Any]], **more: Any
) -> tuple[Studio, Path]:
    project = make_project(tmp_path / "project")
    fake_clo.script(documents=script({"main": items}, **more))
    return start_server(project, FakeAgent()), project


def requests(fake_clo: FakeClo, command: str) -> list[object]:
    """The JSON request of each `clo <command>` call, in order."""
    return [call["request"] for call in fake_clo.calls("clo", command)]


def test_history_serves_each_document_as_optimus_supplied_it_in_its_order(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    items = [
        world.exploration("x1", [world.iteration("t1"), world.iteration("t2")]),
        worked_iteration(),
        world.partial("i1"),
    ]
    studio, _ = serving(start_server, tmp_path, fake_clo, items)

    page = studio.http.get(MAIN).json()

    assert (page["branch"], page["page"], page["next_page"]) == ("main", 1, None)
    assert [item["id"] for item in page["items"]] == ["x1", "i2", "i1"]
    assert same(page["items"], items)
    assert requests(fake_clo, "history") == [{"branch": "main", "page": 1}]


def test_optimus_worked_iteration_reads_with_its_ordered_list_of_input_paths_and_its_artifact_path(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, _ = serving(start_server, tmp_path, fake_clo, [worked_iteration()])

    document = studio.http.get("/api/project/items/i2").json()

    assert document["inputs"] == {
        "images": ["/projects/portrait/attachments/portrait.png", "/projects/portrait/attachments/lighthouse.png"]
    }
    assert document["artifact"] == "/projects/portrait/exports/i2/workflow.json"
    assert studio.http.get(MAIN).json()["items"][0]["inputs"] == document["inputs"]


def test_a_supplied_input_is_a_path_or_a_list_of_paths_and_a_list_keeps_the_order_it_was_given(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    inputs = {"reference": "/projects/portrait/attachments/ref.png", "images": ["/p/b.png", "/p/a.png", "/p/c.png"]}
    studio, _ = serving(start_server, tmp_path, fake_clo, [world.iteration("i1", inputs=inputs)])

    shown = studio.http.get("/api/project/items/i1").json()
    listed = studio.http.get(MAIN).json()["items"][0]

    assert shown["inputs"] == inputs
    assert listed["inputs"] == inputs


@pytest.mark.parametrize(
    "change", [{"diff": "- a\n+ b"}, {"summary": None, "diff": "- a\n+ b"}], ids=["absent", "null"]
)
def test_an_edit_with_no_summary_and_a_diff_reads_and_keeps_its_diff(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, change: dict[str, Any]
) -> None:
    world = World(tmp_path / "work")
    studio, _ = serving(start_server, tmp_path, fake_clo, [world.iteration("i2", change=change), world.iteration("i1")])

    listed = studio.http.get(MAIN)
    shown = studio.http.get("/api/project/items/i2")

    for response in (listed, shown):
        assert response.status_code == 200
    assert listed.json()["items"][0]["change"]["diff"] == "- a\n+ b"
    assert shown.json()["change"]["diff"] == "- a\n+ b"
    assert not shown.json()["change"].get("summary")
    assert listed.json()["items"][1]["change"]["summary"] == "Edit i1"


def test_the_two_run_iteration_keeps_each_run_apart_with_its_files_answers_and_summaries(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio, _ = serving(start_server, tmp_path, fake_clo, [worked_iteration()])

    document = studio.http.get(MAIN).json()["items"][0]

    first, second = document["runs"]
    assert [(r["id"], r["requested"], r["realized"], r["file_count"]) for r in (first, second)] == [
        ("r1", 2, 1, 2),
        ("r2", 1, 1, 1),
    ]
    assert first["samples"][1]["error"] == "Node 7 ran out of memory" and first["samples"][1]["files"] == []
    assert first["answers"][2] == {"question": "light", "file": "portrait.png", "value": False}
    assert first["answers"][3]["unavailable"] == "Mask" and "value" not in first["answers"][3]
    assert (first["summaries"][0]["value"], second["summaries"][0]["value"]) == (1024, 2048)
    assert document["combined"][0] == {"summary_id": "median", "value": 1024, "total": 3, "available": 3, "missing": 0}


def test_history_pages_by_the_number_optimus_names(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    items = [world.iteration("i3"), world.iteration("i2"), world.iteration("i1")]
    studio, _ = serving(start_server, tmp_path, fake_clo, items, page_size=2)

    first = studio.http.get(MAIN).json()
    second = studio.http.get(MAIN, params={"page": first["next_page"]}).json()

    assert ([i["id"] for i in first["items"]], first["next_page"]) == (["i3", "i2"], 2)
    assert ([i["id"] for i in second["items"]], second["page"], second["next_page"]) == (["i1"], 2, None)
    assert requests(fake_clo, "history") == [{"branch": "main", "page": 1}, {"branch": "main", "page": 2}]


def test_an_item_is_read_by_its_id_and_a_try_by_its_own_id(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    tries = [world.iteration("t1"), world.failed("t2", "executing", "The render server refused the graph")]
    exploration = world.exploration("x1", tries)
    studio, _ = serving(start_server, tmp_path, fake_clo, [exploration, worked_iteration()])

    one = studio.http.get("/api/project/items/i2").json()
    group = studio.http.get("/api/project/items/x1").json()
    member = studio.http.get("/api/project/items/t2").json()

    assert same(one, worked_iteration())
    assert same(group, exploration)
    assert (member["state"], member["phase"], member["error"]) == ("failed", "executing", tries[1]["error"])
    assert requests(fake_clo, "show") == [{"id": "i2"}, {"id": "x1"}, {"id": "t2"}]


def test_a_failed_running_and_stopped_iteration_keep_their_phase_and_cause_as_recorded(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    items = [
        world.running("i4"),
        world.stopped("i3", "executing"),
        world.failed("i2", "scoring", "The observer endpoint refused the request"),
        world.iteration("i1"),
    ]
    studio, _ = serving(start_server, tmp_path, fake_clo, items)

    found = {item["id"]: item for item in studio.http.get(MAIN).json()["items"]}

    assert (found["i4"]["state"], found["i4"]["phase"], found["i4"]["ended_at"]) == ("running", "executing", None)
    assert found["i4"]["reason"] == "A cooler key light may help" and found["i4"]["request"] == "Change i4"
    assert (found["i3"]["state"], found["i3"]["phase"], found["i3"]["error"]) == (
        "stopped",
        "executing",
        "Stopped by the operator",
    )
    assert (found["i2"]["state"], found["i2"]["phase"], found["i2"]["error"]) == (
        "failed",
        "scoring",
        "The observer endpoint refused the request",
    )
    assert found["i1"]["state"] == "finished" and found["i1"]["error"] is None


def test_an_exploration_is_one_item_with_its_tries_nested_in_order_and_none_listed_again(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    tries = [world.iteration("t1"), world.failed("t2", "executing", "No candidate ran"), world.iteration("t3")]
    applied = world.exploration("x1", tries, selected="t3", choices=[], actions=[])
    studio, _ = serving(start_server, tmp_path, fake_clo, [applied, world.iteration("i1")])

    items = studio.http.get(MAIN).json()["items"]

    assert [item["id"] for item in items] == ["x1", "i1"]
    assert [member["id"] for member in items[0]["tries"]] == ["t1", "t2", "t3"]
    assert items[0]["selected"] == "t3"


def test_a_document_that_breaks_the_contract_fails_the_read_with_its_actual_cause_like_any_other_optimus_failure(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    broken = world.iteration("i2")
    del broken["started_at"]
    studio, _ = serving(start_server, tmp_path, fake_clo, [world.iteration("i3"), broken, world.iteration("i1")])

    history = studio.http.get(MAIN)
    shown = studio.http.get("/api/project/items/i2")

    for response in (history, shown):
        error = response.json()["error"]
        assert (response.status_code, error["kind"]) == (422, "record_refused")
        assert "started_at" in error["message"]
    assert studio.http.get("/api/project/items/i3").json()["id"] == "i3"


def test_optimus_refusals_reach_the_operator_in_its_own_words_with_the_item_and_run_it_names(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    studio, _ = serving(
        start_server,
        tmp_path,
        fake_clo,
        [world.iteration("i1")],
        errors={
            "i9": {"code": "NOT_FOUND", "message": "No item i9."},
            "i1": {"code": "FAILED", "message": "Node 7 ran out of memory", "iteration": "i1", "run": "r1"},
        },
    )

    unknown = studio.http.get("/api/project/items/i9")
    failed = studio.http.get("/api/project/items/i1")

    for response, code, message in (
        (unknown, "NOT_FOUND", "No item i9."),
        (failed, "FAILED", "Node 7 ran out of memory"),
    ):
        error = response.json()["error"]
        assert (response.status_code, error["kind"], error["message"], error["optimus"]["code"]) == (
            422,
            "record_refused",
            message,
            code,
        )
    assert (failed.json()["error"]["optimus"]["iteration"], failed.json()["error"]["optimus"]["run"]) == ("i1", "r1")
    nobody = studio.http.get("/api/project/branches/nowhere/history")
    assert (nobody.status_code, nobody.json()["error"]["kind"], nobody.json()["error"]["message"]) == (
        404,
        "branch_not_found",
        "No branch nowhere.",
    )


def test_no_card_field_comes_from_the_evidence_call_a_commit_trailer_or_the_file_layout(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    world = World(tmp_path / "work")
    document = world.partial("i1")
    studio, project = serving(start_server, tmp_path, fake_clo, [document])
    (project / "notes.txt").write_text("by hand")
    git(project, "add", "notes.txt")
    message = "CLO-Outcome: abandoned\nCLO-Abandoned: by trailer\nCLO-Output-Dir: elsewhere"
    git(project, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-m", f"clo-change: other\n\n{message}")
    Path(document["runs"][0]["output_dir"], "extra.png").write_bytes(b"not named by any sample")

    item = studio.http.get(MAIN).json()["items"][0]
    studio.http.get("/api/project/items/i1").raise_for_status()
    studio.http.get(
        "/api/project/items/i1/file", params={"path": f"{document['runs'][0]['output_dir']}/image.png"}
    ).raise_for_status()

    assert same(item, document)
    assert [name for sample in item["runs"][0]["samples"] for name in sample["files"]] == ["image.png", "mask.png"]
    assert item["state"] == "finished" and item["error"] is None
    argvs = [[str(argument) for argument in call["argv"]] for call in fake_clo.calls("clo")]  # type: ignore[attr-defined]
    reads = [argv for argv in argvs if argv[0] not in ("start", "status")]  # opening a project asks `status`, no card
    assert reads
    assert all(argv[0] in ("history", "show") and "--request" in argv and "--view" not in argv for argv in reads)


@pytest.mark.parametrize("command", ["history", "show"])
def test_the_requests_are_the_contracts_json_on_the_transport_it_names(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo, command: str
) -> None:
    world = World(tmp_path / "work")
    studio, _ = serving(start_server, tmp_path, fake_clo, [world.iteration("i1")])

    studio.http.get(MAIN if command == "history" else "/api/project/items/i1").raise_for_status()

    (call,) = fake_clo.calls("clo", command)
    argv = [str(argument) for argument in call["argv"]]  # type: ignore[attr-defined]
    assert argv[argv.index("--output") + 1] == "json"
    assert json.dumps(call["request"], sort_keys=True) == json.dumps(
        {"branch": "main", "page": 1} if command == "history" else {"id": "i1"}, sort_keys=True
    )
