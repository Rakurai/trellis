"""The agent discovers handle names and nothing else about trusted values (slice #205, R6)."""

import json
from collections.abc import Callable
from pathlib import Path

from conftest import make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import send
from trusted_support import CANARY, HANDLE, register, unregister

StartServer = Callable[..., Studio]


def test_list_trusted_handles_returns_the_registered_names_in_order_and_never_a_value(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    register(studio.http, HANDLE, CANARY)
    register(studio.http, "alpha", "alpha-value")
    register(studio.http, "gone", "gone-value")
    unregister(studio.http, "gone")
    assert send(studio.http, "What can I use?").status_code == 202

    result = agent.reply().call("list_trusted_handles")

    assert result.refused is False
    assert result.content == {"handles": ["alpha", HANDLE]}
    assert CANARY not in json.dumps(result.content) and "alpha-value" not in json.dumps(result.content)


def test_list_trusted_handles_answers_an_empty_list_when_nothing_is_registered(
    start_server: StartServer, tmp_path: Path
) -> None:
    agent = FakeAgent()
    studio = start_server(make_project(tmp_path / "project"), agent)
    assert send(studio.http, "What can I use?").status_code == 202

    result = agent.reply().call("list_trusted_handles")

    assert (result.refused, result.content) == (False, {"handles": []})
