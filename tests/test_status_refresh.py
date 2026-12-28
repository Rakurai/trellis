"""A failed read of Optimus's `status` is not proof that a branch is gone: the studio keeps the last answer it has, says
why the read failed, and is exact again once Optimus answers."""

from collections.abc import Callable
from pathlib import Path

from card_support import agent_writes, draft_arguments, open_card, submit
from clo_support import FakeClo
from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio

StartServer = Callable[..., Studio]


def names(studio: Studio) -> list[str]:
    return [branch["name"] for branch in studio.http.get("/api/project/branches").json()["branches"]]


def test_a_failed_read_of_status_keeps_the_last_state_and_its_cause_is_shown_until_the_read_recovers(
    start_server: StartServer, fake_clo: FakeClo, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    agent_writes(studio, agent, draft_arguments())
    fake_clo.script(status={"fail": {"code": "BUSY", "message": "Another run holds the project."}})

    unlisted = studio.http.get("/api/project/branches/newer/card")
    listed = studio.http.get("/api/project/branches/main/card")
    submitted = submit(studio.http)

    assert (unlisted.status_code, unlisted.json()["error"]["optimus"]["code"]) == (422, "BUSY")
    assert studio.http.get("/api/project/branches").json()["error"]["optimus"]["code"] == "BUSY"
    assert submitted.json()["error"]["optimus"]["code"] == "BUSY"
    assert listed.status_code == 200 and listed.json()["open"]["change"] == "Make it red"
    assert not fake_clo.calls("clo", "change")

    fake_clo.script()

    assert names(studio) == ["main"]
    assert studio.http.get("/api/project/branches/newer/card").status_code == 404
    recovered = open_card(studio.http)
    assert recovered is not None and (recovered["state"], recovered["change"]) == ("draft", "Make it red")
