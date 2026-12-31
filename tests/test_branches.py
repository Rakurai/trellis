"""Branch organization is durable: placements, Retry replacement, archive and exploration groups survive reopening."""

import itertools
import json
from pathlib import Path
from typing import Any

import pytest

from trellis_studio.tabs import Tabs
from trellis_studio.thread import record_in

MESSAGE = '{"kind":"operator_message","id":"%s","text":"hi","sent_at":"2026-12-14T10:00:00Z"}\n'
FAILED: dict[str, Any] = {"outcome": "failed", "eligible": False, "artifact": False}


def change(identifier: str, parent: str | None, **fields: Any) -> dict[str, Any]:
    return {"id": identifier, "parent": parent, "eligible": True, "artifact": True, "outcome": None, **fields}


def report(*tries: str, search: str = "s1", start: str = "B") -> dict[str, Any]:
    return {
        "id": search,
        "mandate": {"start": start, "goal": "Warmer sky"},
        "tries": [{"number": n, "change": c} for n, c in enumerate(tries, 1)],
    }


def shape(entries: list[dict[str, Any]]) -> list[Any]:
    return [e["change"] if "change" in e else tuple(t["change"] for t in e["tries"]) for e in entries]


def external(tabs: Tabs) -> list[Any]:
    found = [(v["basis"], shape(v["entries"])) for v in tabs.views() if v["external"]]
    return sorted(found, key=repr)


def placed(tabs: Tabs) -> list[str]:
    """Every change in every entry, archived included, once per placement."""
    out: list[str] = []
    for view in tabs.views() + tabs.archived():
        for entry in view["entries"]:
            out += (
                [entry["change"]] if "change" in entry else [t["change"] for t in entry["tries"] if not t.get("linked")]
            )
    return out


def operator(tmp_path: Path) -> tuple[Tabs, str]:
    """A project whose operator accepted the root change B on the first tab."""
    tabs = Tabs(tmp_path)
    tabs.accepted(tabs.active, "B")
    tabs.refresh([change("B", None)])
    return tabs, tabs.active


def test_submitted_title_survives_construction_and_reopening_until_renamed(tmp_path: Path) -> None:
    tabs, op = operator(tmp_path)
    built = change("B", None, outcome="completed", submission={"summary": "Harbor"}, summary="Added a pier")
    tabs.refresh([built])
    reopened = Tabs(tmp_path)
    reopened.refresh([built])
    assert reopened.get(op)["title"] == "Harbor"
    reopened.rename(op, "Dusk")
    reopened.refresh([built])
    assert reopened.get(op)["title"] == "Dusk"


@pytest.mark.parametrize("order", list(itertools.permutations("CDEF")))
def test_external_siblings_never_join_the_operator_branch_whatever_the_enumeration_order(
    tmp_path: Path, order: tuple[str, ...]
) -> None:
    tabs, op = operator(tmp_path)
    parents = {"C": "B", "D": "B", "E": "B", "F": "C"}

    tabs.refresh([change("B", None)] + [change(i, parents[i]) for i in order])

    expected = [("B", ["C", "F"]), ("B", ["D"]), ("B", ["E"])]
    assert external(tabs) == expected
    assert shape(tabs.get(op)["entries"]) == ["B"]
    assert external(Tabs(tmp_path)) == expected


def test_external_work_after_an_operator_edit_cannot_extend_that_branch(tmp_path: Path) -> None:
    tabs, _ = operator(tmp_path)
    base = [change("B", None), change("C", "B")]
    tabs.refresh(base)
    edited = next(v["id"] for v in tabs.views() if v["external"])
    tabs.draft(edited, {"draft_id": "d"})

    tabs.refresh([*base, change("F", "C")])

    assert external(tabs) == [("C", ["F"])]
    assert shape(tabs.get(edited)["entries"]) == ["C"]


@pytest.mark.parametrize("reserved", [True, False])
def test_a_late_report_gathers_tries_found_as_external_work_and_a_missing_report_keeps_them(
    tmp_path: Path, reserved: bool
) -> None:
    tabs, op = operator(tmp_path)
    if reserved:
        tabs.begin_search(op, "s1", "B")
    graph = [change("B", None), change("C", "B"), change("D", "C"), change("E", "D"), change("F", "D")]
    tabs.refresh(graph)
    assert external(tabs) == [("B", ["C", "D"]), ("D", ["E"]), ("D", ["F"])]

    tabs.refresh(graph, reports=[report("C", "D", "E")])
    tabs.refresh(graph, reports=[])

    group = [("B", [("C", "D", "E")])] if not reserved else []
    assert external(Tabs(tmp_path)) == sorted([*group, ("D", ["F"])], key=repr)
    if reserved:
        assert shape(tabs.get(op)["entries"]) == ["B", ("C", "D", "E")]
    assert sorted(placed(tabs)) == ["B", "C", "D", "E", "F"]


@pytest.mark.parametrize(("settle", "tip"), [("adopt", "D"), ("dismiss", "B")])
def test_a_settled_exploration_keeps_its_group_and_its_exact_follow_up_when_reopened_without_reports(
    tmp_path: Path, settle: str, tip: str
) -> None:
    tabs, op = operator(tmp_path)
    tabs.begin_search(op, "s1", "B")
    graph = [change("B", None), change("C", "B"), change("D", "C"), change("E", "D")]
    tabs.refresh(graph, reports=[report("C", "D", "E")])

    cold = Tabs(tmp_path)
    if settle == "adopt":
        cold.adopt(op, "s1", "D")
    else:
        cold.dismiss(op, "s1")
    assert Tabs(tmp_path).get(op)["tip"] == tip

    cold = Tabs(tmp_path)
    cold.draft(op, {"parent": tip})
    cold.accepted(op, "F")
    graph.append(change("F", tip))
    cold.refresh(graph)
    branch = cold.open(tip, op)
    cold.accepted(branch, "G")
    cold.refresh([*graph, change("G", tip)])

    reopened = Tabs(tmp_path)
    entries = reopened.get(op)["entries"]
    assert shape(entries) == ["B", ("C", "D", "E"), "F"]
    assert entries[1]["follow_up"] == "F"
    assert (entries[1]["adopted"], entries[1]["dismissed"]) == (("D", False) if settle == "adopt" else (None, True))
    assert shape(reopened.get(branch)["entries"]) == ["G"] and reopened.get(branch)["basis"] == tip
    assert sorted(placed(reopened)) == ["B", "C", "D", "E", "F", "G"]


def test_a_search_dismissed_before_groups_were_kept_stays_out_of_the_way_but_is_not_scattered(tmp_path: Path) -> None:
    tabs, op = operator(tmp_path)
    tabs.begin_search(op, "s2", "B")
    graph = [change("B", None), change("C", "B"), change("D", "C"), change("X", "B"), change("Y", "X")]
    reports = [report("C", "D"), report("X", "Y", search="s2")]

    tabs.refresh(graph, reports=reports, dismissed={"s1", "s2"})

    assert external(tabs) == []
    archived = tabs.archived()
    assert [shape(v["entries"]) for v in archived] == [[("C", "D")]]
    assert archived[0]["entries"][0]["dismissed"] and archived[0]["external"]
    own = tabs.get(op)["entries"][1]
    assert own["dismissed"] and [t["change"] for t in own["tries"]] == ["X", "Y"]


def test_retry_replaces_the_failed_tip_each_time_keeps_every_attempt_and_cancel_changes_nothing(tmp_path: Path) -> None:
    tabs, tab = operator(tmp_path)
    tabs.accepted(tab, "C")
    tabs.refresh([change("B", None), change("C", "B", **FAILED)])

    tabs.draft(tab, {"retry_of": "C", "parent": "B"})
    tabs.draft(tab, None)
    assert shape(tabs.get(tab)["entries"]) == ["B", "C"]

    tabs.draft(tab, {"retry_of": "C", "parent": "B"})
    tabs.accepted(tab, "D")
    tabs.refresh([change("B", None), change("C", "B", **FAILED), change("D", "B", **FAILED)])
    tabs.draft(tab, {"parent": "B"})
    tabs.accepted(tab, "E")
    tabs.refresh([change("B", None), change("E", "B", **FAILED)])
    tabs.draft(tab, {"parent": "E"})
    tabs.accepted(tab, "F")

    entries = Tabs(tmp_path).get(tab)["entries"]
    assert entries == [
        {"change": "B", "prior": []},
        {"change": "E", "prior": ["C", "D"]},
        {"change": "F", "prior": []},
    ]


def test_open_forks_explicitly_at_the_same_tip_navigates_to_the_owner_and_makes_scratch(tmp_path: Path) -> None:
    tabs = Tabs(tmp_path)
    tab = tabs.active
    log = tmp_path / "threads" / tab
    log.mkdir(parents=True)
    (log / "turns.jsonl").write_text(MESSAGE % "m0" + MESSAGE % "m1")
    tabs.accepted(tab, "B")
    tabs.refresh([change("B", None)])

    fork = tabs.open("B", tab)
    scratch = tabs.open(None)

    link = record_in(tmp_path / "threads" / fork)
    assert link is not None and link.parent is not None and (link.parent.thread_id, link.parent.count) == (tab, 2)
    assert (tabs.get(fork)["basis"], tabs.get(fork)["entries"]) == ("B", [])
    assert tabs.get(scratch)["tip"] is None and scratch not in (tab, fork)
    assert tabs.open("B") == tab and tabs.active == tab


def test_archiving_keeps_a_draft_only_branch_whole_and_late_work_still_lands_in_it(tmp_path: Path) -> None:
    tabs = Tabs(tmp_path)
    first = tabs.active
    tabs.open(None)
    tabs.draft(first, {"draft_id": "d", "revision": 1})
    tabs.rename(first, "Warm light")
    before = tabs.get(first)

    tabs.close(first)

    assert first not in [v["id"] for v in tabs.views()]
    assert [v["id"] for v in Tabs(tmp_path).archived()] == [first]
    assert tabs.get(first) == before
    tabs.accepted(first, "C")
    tabs.refresh([change("C", None)])
    tabs.restore(first)
    restored = Tabs(tmp_path).get(first)
    assert (restored["title"], restored["tip"], shape(restored["entries"])) == ("Warm light", "C", ["C"])
    assert tabs.active == first


def test_records_from_before_organization_keep_their_tip_and_are_not_extended_by_external_work(tmp_path: Path) -> None:
    record: dict[str, Any] = {
        "id": "a",
        "title": "Old",
        "tip": "c1",
        "pending": None,
        "draft": None,
        "parent_tab": None,
        "parent": "c1",
        "attempt": None,
        "offsets": {},
    }
    (tmp_path / "tabs.json").write_text(json.dumps({"active": "a", "tabs": [record], "closed": []}))

    tabs = Tabs(tmp_path)
    tabs.refresh([change("c1", None), change("c2", "c1")])

    assert shape(tabs.get("a")["entries"]) == ["c1"] and not tabs.get("a")["external"]
    assert external(tabs) == [("c1", ["c2"])]
    assert tabs.open("c1") == "a"


def test_late_report_splits_the_remaining_chain_at_the_real_parent(tmp_path: Path) -> None:
    tabs = Tabs(tmp_path)
    graph = [change(key, previous) for key, previous in zip("ABCDEF", [None, *"ABCDE"], strict=True)]
    tabs.refresh(graph)
    assert len(tabs.views()) == 1
    original = tabs.active
    tabs.refresh(graph, reports=[report("C", "D", "E")])
    cold = Tabs(tmp_path)
    assert cold.get(original)["basis"] == "E"
    assert shape(cold.get(original)["entries"]) == ["F"]
    assert external(cold) == sorted([(None, ["A", "B"]), ("B", [("C", "D", "E")]), ("E", ["F"])], key=repr)


@pytest.mark.parametrize("archive", [True, False])
def test_grouping_the_last_entry_preserves_the_original_working_context(tmp_path: Path, archive: bool) -> None:
    tabs, _ = operator(tmp_path)
    graph = [change("B", None), change("C", "B")]
    tabs.refresh(graph)
    tab = tabs.open("C")
    if archive:
        tabs.close(tab)
    else:
        directory = tabs.directory(tab)
        directory.mkdir(parents=True)
        (directory / "turns.jsonl").write_text(MESSAGE % "one")
    tabs.refresh(graph, reports=[report("C")])
    cold = Tabs(tmp_path)
    if archive:
        assert (cold.get(tab) in cold.archived()) and shape(cold.get(tab)["entries"]) == ["C"]
        assert cold.open("C") == tab and cold.active == tab
        group = next(e for t in cold.views() for e in t["entries"] if "search" in e)
        assert group["tries"] == [{"change": "C", "number": 1, "linked": True}]
    else:
        assert (cold.get(tab)["basis"], cold.get(tab)["entries"]) == ("C", [])
    assert sorted(placed(cold)) == ["B", "C"]


def test_blank_and_same_basis_branches_have_distinct_durable_names(tmp_path: Path) -> None:
    tabs, op = operator(tmp_path)
    for _ in range(2):
        tabs.open(None)
        tabs.open("B", op)
    tabs.refresh([change("B", None)])
    titles = [item["title"] for item in tabs.views()]
    assert len(set(titles)) == len(titles) == 5
    assert [item["title"] for item in Tabs(tmp_path).views()] == titles


@pytest.mark.parametrize("order", list(itertools.permutations("CDE")))
def test_tries_in_an_operator_renamed_branch_stay_there_and_are_linked_from_the_late_report_group(
    tmp_path: Path, order: tuple[str, ...]
) -> None:
    tabs, op = operator(tmp_path)
    tabs.begin_search(op, "s1", "B")
    graph = [change("B", None), change("C", "B"), change("D", "C"), change("E", "D")]
    tabs.refresh(graph)
    renamed = next(v["id"] for v in tabs.views() if v["external"])
    tabs.rename(renamed, "Kept by me")
    late = report(*order)

    tabs.refresh(graph, reports=[late])
    tabs.refresh(graph, reports=[])

    for cold in (tabs, Tabs(tmp_path)):
        group = cold.get(op)["entries"][1]
        assert [(t["change"], t.get("linked")) for t in group["tries"]] == [(c, True) for c in order]
        owner = cold.get(renamed)
        assert (owner["title"], owner["external"], shape(owner["entries"])) == ("Kept by me", False, ["C", "D", "E"])
        assert shape(cold.get(op)["entries"][:1]) == ["B"]
        assert cold.open("D") == renamed
        assert [v["id"] for v in cold.views()].count(renamed) == 1


@pytest.mark.parametrize(("adopt", "basis"), [(True, "D"), (False, "B")])
def test_a_linked_try_keeps_its_owner_and_the_exact_follow_up_after_settlement(
    tmp_path: Path, adopt: bool, basis: str
) -> None:
    tabs, op = operator(tmp_path)
    tabs.begin_search(op, "s1", "B")
    graph = [change("B", None), change("C", "B"), change("D", "C")]
    tabs.refresh(graph)
    renamed = next(v["id"] for v in tabs.views() if v["external"])
    tabs.rename(renamed, "Kept by me")
    tabs.refresh(graph, reports=[report("C", "D")])

    if adopt:
        tabs.adopt(op, "s1", "D")
    else:
        tabs.dismiss(op, "s1")
    tabs.draft(op, {"parent": basis})
    tabs.accepted(op, "F")
    tabs.refresh([*graph, change("F", basis)])

    cold = Tabs(tmp_path)
    entries = cold.get(op)["entries"]
    assert shape(entries) == ["B", ("C", "D"), "F"]
    assert entries[1]["adopted"] == ("D" if adopt else None)
    assert entries[1]["dismissed"] is not adopt
    assert entries[1]["follow_up"] == "F"
    assert cold.get(op)["tip"] == "F"
    assert shape(cold.get(renamed)["entries"]) == ["C", "D"]
    assert cold.open("D") == renamed
    assert cold.open("F") == op


def test_a_change_from_another_basis_is_not_the_follow_up_of_the_adopted_try(tmp_path: Path) -> None:
    tabs, op = operator(tmp_path)
    tabs.begin_search(op, "s1", "B")
    graph = [change("B", None), change("C", "B"), change("D", "C")]
    tabs.refresh(graph, reports=[report("C", "D")])
    tabs.draft(op, {"parent": "B"})
    tabs.adopt(op, "s1", "D")

    tabs.accepted(op, "F")

    entries = Tabs(tmp_path).get(op)["entries"]
    assert shape(entries) == ["B", ("C", "D"), "F"] and entries[1]["follow_up"] is None


def test_a_search_reserved_after_its_report_took_the_tries_keeps_them_once_in_the_branch(tmp_path: Path) -> None:
    tabs, op = operator(tmp_path)
    graph = [change("B", None), change("C", "B"), change("D", "C"), change("E", "D")]
    tabs.refresh(graph, reports=[report("C", "D")])

    tabs.begin_search(op, "s1", "B")

    cold = Tabs(tmp_path)
    assert shape(cold.get(op)["entries"]) == ["B", ("C", "D")]
    assert external(cold) == [("D", ["E"])]
    assert sorted(placed(cold)) == ["B", "C", "D", "E"]


def test_a_claimed_branch_is_not_extended_and_locating_a_dismissed_try_restores_its_owner(tmp_path: Path) -> None:
    tabs, _ = operator(tmp_path)
    graph = [change("B", None), change("C", "B")]
    tabs.refresh(graph)
    workspace = next(v["id"] for v in tabs.views() if v["external"])
    tabs.claim_branch(workspace)

    tabs.refresh([*graph, change("F", "C")])

    cold = Tabs(tmp_path)
    assert external(cold) == [("C", ["F"])] and shape(cold.get(workspace)["entries"]) == ["C"]
    assert not cold.get(workspace)["external"]

    later = [*graph, change("X", "B"), change("Y", "X")]
    cold.refresh(later, reports=[report("X", "Y", search="s9")], dismissed={"s9"})
    hidden = next(v["id"] for v in cold.archived())
    assert cold.open("Y") == hidden and hidden in [v["id"] for v in cold.views()] and cold.active == hidden
