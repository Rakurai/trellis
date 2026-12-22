"""An exploration read from `clo show <optimization_id>`: one record with its tries, as Optimus recorded them."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from clo_support import FakeClo
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]

FIXTURES = Path(__file__).parent / "fixtures/caller"
EXPLORATION = "/api/project/explorations/opt-4"
FIRST_TRY = "9fb1d3e5a7c9112b3d5f7a9c1e3b5d7f9a0c2e4b"
ABANDONED = "b1d3f5a7c9e1233b5d7f9b1d3f5a7c9e1b2d4f6a"
LAST_TRY = "d3f5a7c9e1b3455d7f9b1d3f5a7c9e1b3c4e6a8c"


def started(start_server: StartServer, tmp_path: Path) -> Studio:
    return start_server(make_project(tmp_path / "project"), FakeAgent())


def optimization_record() -> dict[str, Any]:
    """The hand-assembled `opt-4` record the fake serves, for a test to alter."""
    return cast(dict[str, Any], json.loads((FIXTURES / "optimization-record.json").read_text()))


def serve(fake_clo: FakeClo, record: dict[str, Any]) -> None:
    fake_clo.script(show={"opt-4": {"record": record}})


def test_an_exploration_is_one_record_with_every_try_in_the_order_recorded_and_the_end_as_recorded(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio = started(start_server, tmp_path)

    exploration = studio.http.get(EXPLORATION).json()

    identity = (exploration["optimization_id"], exploration["state"], exploration["found_via"])
    assert identity == ("opt-4", "applied", "branch")
    assert exploration["goal"] == "Cut the execution time and keep a lighthouse visible in every image."
    conditions = exploration["target_conditions"]
    assert [condition["condition_id"] for condition in conditions] == ["c-duration", "c-lighthouse"]
    assert exploration["budget"] == 6
    assert exploration["controls"]["model_turns"] == 40
    members = exploration["members"]
    assert [(member["status"], member["try_id"], member["ordinal"], member["commit"]) for member in members] == [
        ("try", "try-5", 1, FIRST_TRY),
        ("abandoned", "try-6", 2, ABANDONED),
        ("try", "try-7", 3, LAST_TRY),
    ]
    abandoned = members[1]
    assert abandoned["failed_stage"] == "execution"
    assert abandoned["reason"] == "No attempt produced a runnable candidate within the repair allowance."
    assert abandoned["request"]["instruction"] == "Drop the second stage and upscale the first-stage image."
    tried = members[2]
    assert (tried["measurement_status"], tried["counts"]["completed"]) == ("measured", 1)
    assert tried["request"]["instruction"].startswith("Lower the second-stage step count")
    assert exploration["end"]["stop_reason"] == "target_met"
    assert exploration["end"]["target_status"] == "met"
    assert exploration["end"]["counts"] == {"completed": 2, "abandoned": 1, "budget": 6}
    assert exploration["adoption"]["selected_commit"] == LAST_TRY
    assert not {"score", "rank", "best", "recommended"} & exploration.keys()
    asked = [cast(list[str], call["argv"]) for call in fake_clo.calls(command="show")]
    assert asked == [["show", "opt-4", "--view", "record", "-o", "json"]]


def test_an_exploration_that_applies_an_earlier_try_still_lists_the_later_ones_after_its_branch_is_gone(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio = started(start_server, tmp_path)
    record = optimization_record()
    record["found_via"] = "second_parent"
    record["selection"]["selected_commit"] = FIRST_TRY
    record["adoption"]["selected_commit"] = FIRST_TRY
    serve(fake_clo, record)

    exploration = studio.http.get(EXPLORATION).json()

    assert exploration["found_via"] == "second_parent"
    assert exploration["adoption"]["selected_commit"] == FIRST_TRY
    assert [member["commit"] for member in exploration["members"]] == [FIRST_TRY, ABANDONED, LAST_TRY]


def test_an_exploration_still_running_has_no_end_and_no_stop_reason(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio = started(start_server, tmp_path)
    record = optimization_record()
    record["state"], record["reserves_target"] = "unfinished", True
    del record["end"], record["selection"], record["adoption"]
    serve(fake_clo, record)

    exploration = studio.http.get(EXPLORATION).json()

    assert exploration["state"] == "unfinished"
    assert exploration["end"] is None and exploration["adoption"] is None
    assert len(exploration["members"]) == 3


def test_a_try_that_cannot_be_read_says_so_and_the_other_tries_still_show(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio = started(start_server, tmp_path)
    record = optimization_record()
    broken = copy.deepcopy(record["members"][1])
    del broken["failed_stage"]
    record["members"][1] = broken
    serve(fake_clo, record)

    members = studio.http.get(EXPLORATION).json()["members"]

    assert [(member["status"], member.get("commit")) for member in members] == [
        ("try", FIRST_TRY),
        ("unreadable", ABANDONED),
        ("try", LAST_TRY),
    ]
    assert "failed_stage" in members[1]["message"]


def test_an_exploration_record_without_its_start_is_refused_for_that_exploration_alone(
    start_server: StartServer, tmp_path: Path, fake_clo: FakeClo
) -> None:
    studio = started(start_server, tmp_path)
    record = optimization_record()
    del record["start"]
    serve(fake_clo, record)

    refused = studio.http.get(EXPLORATION)

    assert refused.status_code == 422
    assert refused.json()["error"]["kind"] == "record_refused"
    assert "start" in refused.json()["error"]["message"]
    assert studio.http.get("/api/project/branches/main/records").status_code == 200


def test_opening_a_completed_try_reads_the_same_record_detail_as_a_change(
    start_server: StartServer, tmp_path: Path
) -> None:
    studio = started(start_server, tmp_path)

    detail = studio.http.get(f"/api/project/records/{LAST_TRY}").json()

    assert detail["kind"] == "optimization_try"
    assert detail["try_id"] == "try-7"
    assert detail["intervention"] == "Reduced the second-stage steps from 30 to 18."
    assert [output["output_id"] for output in detail["outputs"]] == ["output-1"]
    assert detail["lesson"] == "Fewer second-stage steps cut the time without losing the lighthouse."
    assert detail["diff"]["patch"] == "-seed 1\n+seed 2\n"
