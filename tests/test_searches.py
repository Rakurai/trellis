import asyncio
import stat
import sys
from pathlib import Path

import pytest
from loam.client import Refused

from trellis_studio.api import Optimus
from trellis_studio.errors import InvalidAction
from trellis_studio.searches import Searches

CLI = """#!{python}
import json, pathlib, sys

action = sys.argv[1]
request = json.load(sys.stdin)
root = pathlib.Path(request["project"])
with (root / "calls").open("a") as calls:
    calls.write(action + "\\n")
mode = (root / "mode").read_text() if (root / "mode").exists() else "ok"
if mode == "refuse":
    print(json.dumps({{"errors": [{{"field": "mandate.goal", "message": "Goal is required."}}]}}))
    sys.exit(1)
if mode == "fail":
    print("traceback mentioning " + json.dumps(request))
    sys.exit(2)
if action == "describe":
    print(json.dumps({{"defaults": {{"max_tries": 5}}}}))
elif action == "list" and mode == "damaged":
    print(json.dumps([{{"id": "e1", "error": "Unreadable report"}}, {{"id": "e2"}}]))
elif action == "list":
    print(json.dumps([{{"id": "e1"}}, {{"id": "e2"}}]))
elif action == "activity":
    print(json.dumps([]))
elif action == "read" and mode == "broken" and request["id"] == "e1":
    print(json.dumps({{"id": "e1", "tries": "invalid"}}))
elif action == "read":
    print(json.dumps({{"id": request["id"], "ended_at": "t", "accepted_at":"t",
                      "mandate": {{"scope":"prompt","max_tries":1,"goal": "goal " + request["id"]}}}}))
elif action == "start":
    print(json.dumps({{"id": "e3"}}))
else:
    print(json.dumps({{}}))
"""


def searches(tmp_path: Path) -> Searches:
    command = tmp_path / "clo"
    command.write_text(CLI.format(python=sys.executable))
    command.chmod(command.stat().st_mode | stat.S_IXUSR)
    return Searches(tmp_path, str(command))


def calls(tmp_path: Path) -> list[str]:
    return (tmp_path / "calls").read_text().split()


async def settled(s: Searches) -> None:
    assert s.task is not None
    await s.task


def test_dismissed_report_stays_readable_for_criteria_provenance(tmp_path: Path) -> None:
    async def scenario() -> None:
        (tmp_path / ".trellis").mkdir()
        (tmp_path / ".trellis" / "dismissed.json").write_text('["e1"]')
        s = searches(tmp_path)
        await s.refresh()
        assert s.view is not None
        assert s.view["dismissed"] == ["e1"]
        assert [record["id"] for record in s.view["records"]] == ["e1", "e2"]

    asyncio.run(scenario())


def test_describe_is_read_once_and_ended_reports_are_not_reread(tmp_path: Path) -> None:
    async def scenario() -> None:
        s = searches(tmp_path)
        await s.refresh()
        assert s.view and {record["id"] for record in s.view["records"]} == {"e1", "e2"}
        before = calls(tmp_path)
        assert "describe" in before
        await s.refresh()
        assert not {"describe", "read"}.intersection(calls(tmp_path)[len(before) :])
        assert s.view and {record["id"] for record in s.view["records"]} == {"e1", "e2"}

    asyncio.run(scenario())


def test_explore_returns_the_accepted_id(tmp_path: Path) -> None:
    async def scenario() -> str | None:
        s = searches(tmp_path)
        accepted = await s.act("explore", {"mandate": {"goal": "g"}})
        await settled(s)
        return accepted

    assert asyncio.run(scenario()) == "e3"


def test_refusal_exit_reports_dotted_fields(tmp_path: Path) -> None:
    async def scenario() -> None:
        s = searches(tmp_path)
        (tmp_path / "mode").write_text("refuse")
        await s.act("explore", {"mandate": {"goal": ""}})

    with pytest.raises(Refused) as caught:
        asyncio.run(scenario())
    assert caught.value.errors == [{"field": "mandate.goal", "message": "Goal is required."}]


def test_failure_exit_is_sanitized_and_distinct_from_refusal(tmp_path: Path) -> None:
    async def scenario() -> None:
        s = searches(tmp_path)
        (tmp_path / "mode").write_text("fail")
        await s.act("explore", {"mandate": {"goal": "private goal text"}})

    with pytest.raises(InvalidAction) as caught:
        asyncio.run(scenario())
    message = str(caught.value)
    assert "exit 2" in message and "ref " in message
    assert "private goal text" not in message and str(tmp_path) not in message


def test_missing_installation_leaves_studio_usable_and_refuses_explore(tmp_path: Path) -> None:
    s = Searches(tmp_path, str(tmp_path / "absent"))
    assert s.poll() is None
    with pytest.raises(InvalidAction, match="not installed"):
        asyncio.run(s.act("explore", {"mandate": {}}))


def test_failed_refresh_keeps_last_good_data_marked_stale(tmp_path: Path) -> None:
    async def scenario() -> None:
        s = searches(tmp_path)
        await s.refresh()
        (tmp_path / "mode").write_text("fail")
        await s.refresh()
        assert s.view is not None
        assert s.view["stale"] is True
        assert "exit 2" in s.view["error"]
        assert [record["id"] for record in s.view["records"]] == ["e1", "e2"]
        (tmp_path / "mode").write_text("ok")
        await s.refresh()
        assert s.view["stale"] is False and s.view["error"] is None

    asyncio.run(scenario())


def test_first_refresh_failure_reports_error_without_records(tmp_path: Path) -> None:
    async def scenario() -> None:
        s = searches(tmp_path)
        (tmp_path / "mode").write_text("refuse")
        await s.refresh()
        assert s.view is not None
        assert s.view["records"] == [] and "refused" in s.view["error"]
        assert Optimus.model_validate(s.view).description is None

    asyncio.run(scenario())


def test_bad_report_leaves_its_sibling_readable_on_cold_open(tmp_path: Path) -> None:
    async def scenario() -> None:
        s = searches(tmp_path)
        (tmp_path / "mode").write_text("broken")
        await s.refresh()
        view = Optimus.model_validate(s.view)
        assert [r.id for r in view.records] == ["e2"]
        assert view.error and "e1" in view.error
        (tmp_path / "mode").write_text("ok")
        await s.refresh()
        assert [r.id for r in Optimus.model_validate(s.view).records] == ["e1", "e2"]
        (tmp_path / "mode").write_text("damaged")
        await s.refresh()
        retained = Optimus.model_validate(s.view)
        assert retained.stale and retained.error and "e1" in retained.error
        assert [r.id for r in retained.records] == ["e1", "e2"]
        await asyncio.to_thread(Path(s.command).unlink)
        lost = Optimus.model_validate(s.poll())
        assert lost.stale and len(lost.records) == 2

    asyncio.run(scenario())
