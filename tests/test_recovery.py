"""Stored indexes are never replaced when damaged, and tabs describe failed tips and shared history faithfully."""

import json
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.tabs import IndexProblem, Tabs
from trellis_studio.thread import record_in
from trellis_studio.workspaces import Workspaces

MESSAGE = '{"kind":"operator_message","id":"%s","text":"hi","sent_at":"2026-12-14T10:00:00Z"}\n'


def write_log(state: Path, tab: str, count: int) -> None:
    directory = state / "threads" / tab
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "turns.jsonl").write_text("".join(MESSAGE % f"m{i}" for i in range(count)))


def append_log(state: Path, tab: str, count: int) -> None:
    with (state / "threads" / tab / "turns.jsonl").open("a") as log:
        log.write("".join(MESSAGE % f"n{i}" for i in range(count)))


def change(identifier: str, parent: str | None, **fields: Any) -> dict[str, Any]:
    return {"id": identifier, "parent": parent, "eligible": True, "artifact": True, "outcome": None, **fields}


@pytest.mark.parametrize(
    "damaged",
    [
        b"{not json",
        b"[]",
        json.dumps({"active": "a", "tabs": [{"id": "a"}], "closed": []}).encode(),
        json.dumps({"active": "a", "tabs": [], "closed": [], "parents": {"c": 3}}).encode(),
    ],
)
def test_a_damaged_tab_index_allows_navigation_in_memory_and_is_left_exactly_as_found(
    tmp_path: Path, damaged: bytes
) -> None:
    (tmp_path / "tabs.json").write_bytes(damaged)

    tabs = Tabs(tmp_path)
    scratch = tabs.open(None)
    tabs.refresh([change("c1", None)])

    assert tabs.damaged and tabs.problem is not None and "tabs.json" in tabs.problem
    assert tabs.active == scratch
    assert [v["entries"] for v in tabs.views() if v["external"]] == [[{"change": "c1", "prior": []}]]
    assert (tmp_path / "tabs.json").read_bytes() == damaged
    assert sorted(p.name for p in tmp_path.iterdir()) == ["tabs.json"]


def test_a_missing_index_warns_only_when_the_project_already_has_changes(tmp_path: Path) -> None:
    (tmp_path / "new").mkdir()
    (tmp_path / "old").mkdir()
    new, old = Tabs(tmp_path / "new"), Tabs(tmp_path / "old")
    new.accepted(new.active, "c1")

    new.refresh([change("c1", None)])
    old.refresh([change("c1", None)])

    assert new.problem is None and not new.damaged
    assert old.problem is not None and "not recovered" in old.problem
    assert [v["entries"] for v in old.views() if v["external"]] == [[{"change": "c1", "prior": []}]]


def test_a_missing_tab_index_starts_with_one_blank_tab_and_survives_reopening(tmp_path: Path) -> None:
    tabs = Tabs(tmp_path)
    first = tabs.active

    assert [t["id"] for t in Tabs(tmp_path).views()] == [first]


def test_a_damaged_workspace_index_blocks_every_write_and_stays_byte_identical(tmp_path: Path) -> None:
    record = tmp_path / ".trellis" / "workspaces.json"
    record.parent.mkdir()
    damaged = b'{"workspaces": [{"id": "w1"}, {"id": 7}]}'
    record.write_bytes(damaged)
    workspaces = Workspaces(tmp_path, {})

    with pytest.raises(IndexProblem):
        workspaces.views()
    with pytest.raises(IndexProblem):
        workspaces.rubric("w1", {})
    with pytest.raises(IndexProblem):
        workspaces.remove("w1")

    assert workspaces.problem() is not None
    assert record.read_bytes() == damaged


def test_a_valid_or_absent_workspace_index_reads_normally(tmp_path: Path) -> None:
    workspaces = Workspaces(tmp_path, {})
    assert workspaces.views() == []
    assert workspaces.problem() is None

    record = tmp_path / ".trellis" / "workspaces.json"
    record.parent.mkdir()
    record.write_text(json.dumps({"workspaces": [{"id": "w1", "parent": "c1", "rubric": {"a": 1}}]}))
    workspaces.rubric("w1", {"b": 2})

    assert [(v["id"], v["rubric"]) for v in workspaces.views()] == [("w1", {"b": 2})]


@pytest.mark.parametrize("usable", [True, False])
def test_failed_tip_reports_outcome_independently_of_eligibility(tmp_path: Path, usable: bool) -> None:
    tabs = Tabs(tmp_path)
    tab = tabs.open("c1")
    tabs.refresh([change("c1", None, outcome="failed", eligible=usable, artifact=usable)])

    view = tabs.get(tab)

    assert view["outcome"] == "failed"
    assert (view["attempt"] is None) == usable
    assert Tabs(tmp_path).get(tab)["outcome"] == "failed"


def test_apply_of_an_ancestor_shares_the_conversation_up_to_the_nearest_adopted_ancestor(tmp_path: Path) -> None:
    tabs = Tabs(tmp_path)
    tab = tabs.active
    write_log(tmp_path, tab, 2)
    tabs.accepted(tab, "c1")
    append_log(tmp_path, tab, 3)
    tabs.accepted(tab, "c2")
    tabs.refresh([change("c1", None), change("c2", "c1"), change("try", "c1", eligible=False)])

    child = tabs.open("try", tab)

    link = record_in(tmp_path / "threads" / child)
    assert link is not None and link.parent is not None
    assert (link.parent.thread_id, link.parent.count) == (tab, 2)
    assert Tabs(tmp_path).get(child)["parent_tab"] == tab
