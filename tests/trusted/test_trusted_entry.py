"""Registering a trusted value (slice #205, R1 to R3 and R7), through the real routes and real Git, with the operating
system's credential store an in-memory fake. The route contract is in `trusted_support`.

Every response and every log line of each flow is read for the distinctive value, its length and its hash.
"""

import hashlib
import json
import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import LOOPBACK_BASE_URL, git, make_project
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import send, state_root
from trellis_studio.app import create_app
from trusted_support import (
    CANARY,
    HANDLE,
    TRUSTED,
    MemoryKeyring,
    error_kind,
    everything_under,
    listed,
    register,
    remove_credential_store,
    unregister,
)

MakeClient = Callable[..., TestClient]
StartServer = Callable[..., Studio]


def studio_on(make_client: MakeClient, tmp_path: Path, name: str = "project") -> tuple[TestClient, Path]:
    project = make_project(tmp_path / name)
    return make_client(project=project), project


def open_studio(project: Path) -> TestClient:
    """A studio on `project`, to use as a context manager so its project lock is released when the block ends."""
    return TestClient(create_app(project_path=project), base_url=LOOPBACK_BASE_URL, client=("127.0.0.1", 50000))


def leaks(text: str, value: str = CANARY) -> bool:
    return value in text or str(len(value)) in text.split() or hashlib.sha256(value.encode()).hexdigest() in text


def test_a_registered_value_is_kept_in_the_credential_store_and_in_no_file_trellis_owns_or_git_history(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    studio, project = studio_on(make_client, tmp_path)

    response = register(studio, HANDLE, CANARY)

    assert (response.status_code, response.json()) == (200, {"handle": HANDLE, "outcome": "registered"})
    assert credential_store.values() == [CANARY]
    assert listed(studio) == {"store_available": True, "handles": [{"handle": HANDLE, "state": "resolved"}]}
    assert not [path for path, text in everything_under(project).items() if CANARY in text]
    assert CANARY not in git(project, "log", "--all", "-p", "--format=%B")
    assert CANARY not in git(project, "stash", "list")
    assert HANDLE in json.dumps(everything_under(state_root(project)))  # the handle names are kept in the project
    assert not leaks(response.text + caplog.text)


def test_the_credential_store_entry_belongs_to_the_project_so_two_projects_may_use_one_handle_and_a_move_keeps_it(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring
) -> None:
    first_path = make_project(tmp_path / "first")
    second, _ = studio_on(make_client, tmp_path, "second")
    with open_studio(first_path) as first:
        register(first, HANDLE, "alpha-value")
        register(second, HANDLE, "beta-value")
        assert sorted(credential_store.values()) == ["alpha-value", "beta-value"]

    moved = first_path.rename(tmp_path / "moved")
    with open_studio(moved) as reopened:
        assert listed(reopened)["handles"] == [{"handle": HANDLE, "state": "resolved"}]


def test_any_nonempty_text_is_accepted_verbatim_with_no_length_floor(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring
) -> None:
    studio, _ = studio_on(make_client, tmp_path)

    assert register(studio, "short", "x").status_code == 200
    assert register(studio, "padded", "  two spaces and a tab\t ").status_code == 200
    assert register(studio, "multiline", "line one\nline two").status_code == 200

    assert sorted(credential_store.values()) == sorted(["x", "  two spaces and a tab\t ", "line one\nline two"])


def test_replacing_changes_what_the_handle_names_and_deleting_leaves_it_unlisted(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring
) -> None:
    studio, _ = studio_on(make_client, tmp_path)
    register(studio, HANDLE, "first-value")

    replaced = register(studio, HANDLE, "second-value")
    assert (replaced.status_code, replaced.json()) == (200, {"handle": HANDLE, "outcome": "replaced"})
    assert credential_store.values() == ["second-value"]

    deleted = unregister(studio, HANDLE)
    assert (deleted.status_code, deleted.json()) == (200, {"handle": HANDLE, "outcome": "deleted"})
    assert credential_store.values() == []
    assert listed(studio)["handles"] == []
    missing = unregister(studio, HANDLE)
    assert (missing.status_code, error_kind(missing)) == (404, "trusted_handle_not_found")


def test_a_handle_whose_store_entry_is_missing_is_listed_as_unresolved(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring
) -> None:
    studio, _ = studio_on(make_client, tmp_path)
    register(studio, HANDLE, CANARY)

    credential_store.entries.clear()

    assert listed(studio)["handles"] == [{"handle": HANDLE, "state": "unresolved"}]


@pytest.mark.parametrize(
    "body",
    [
        {"value": ""},
        {"value": {"nested": CANARY}},
        {"value": [CANARY]},
        {"value": 12345},
        {"value": None},
        {"other": CANARY},
        {"value": "ok", "extra": CANARY},
    ],
)
def test_a_value_that_does_not_validate_is_refused_and_the_error_echoes_none_of_the_input(
    make_client: MakeClient,
    tmp_path: Path,
    credential_store: MemoryKeyring,
    caplog: pytest.LogCaptureFixture,
    body: object,
) -> None:
    caplog.set_level(logging.DEBUG)
    studio, _ = studio_on(make_client, tmp_path)

    response = studio.put(f"{TRUSTED}/{HANDLE}", json=body)

    assert (response.status_code, error_kind(response)) == (422, "trusted_entry_invalid")
    assert not leaks(response.text + caplog.text)
    assert "12345" not in response.text
    assert credential_store.values() == []


def test_a_body_that_is_not_json_is_refused_without_echoing_it(
    make_client: MakeClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    studio, _ = studio_on(make_client, tmp_path)

    truncated = f'{{"value": "{CANARY}'

    response = studio.put(f"{TRUSTED}/{HANDLE}", content=truncated, headers={"content-type": "application/json"})

    assert (response.status_code, error_kind(response)) == (422, "trusted_entry_invalid")
    assert not leaks(response.text + caplog.text)


def test_a_value_in_the_query_string_is_not_accepted_or_echoed(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    studio, _ = studio_on(make_client, tmp_path)

    response = studio.put(f"{TRUSTED}/{HANDLE}?value={CANARY}")

    assert (response.status_code, error_kind(response)) == (422, "trusted_entry_invalid")
    assert not leaks(response.text)
    assert credential_store.values() == []


@pytest.mark.parametrize("handle", ["has space", "a" * 65, "semi;colon", "dot.name"])
def test_a_handle_that_is_not_a_public_name_is_refused(make_client: MakeClient, tmp_path: Path, handle: str) -> None:
    studio, _ = studio_on(make_client, tmp_path)

    response = register(studio, handle, CANARY)

    assert (response.status_code, error_kind(response)) == (422, "trusted_entry_invalid")
    assert not leaks(response.text)


def test_a_failure_of_the_store_is_explained_in_words_without_the_value_and_the_studio_keeps_working(
    make_client: MakeClient, tmp_path: Path, credential_store: MemoryKeyring, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    studio, project = studio_on(make_client, tmp_path)
    credential_store.write_failure = RuntimeError(f"keychain refused the value {CANARY}")

    response = register(studio, HANDLE, CANARY)

    assert (response.status_code, error_kind(response)) == (500, "trusted_entry_failed")
    assert response.json()["error"]["message"]
    assert not leaks(response.text + caplog.text)
    assert "RuntimeError" in caplog.text  # the class of the failure is logged, never its text
    assert listed(studio)["handles"] == []
    assert not [path for path, text in everything_under(project).items() if CANARY in text]
    assert studio.get("/api/studio").status_code == 200


def test_without_a_usable_credential_store_registration_is_refused_in_words_and_the_rest_of_the_studio_works(
    make_client: MakeClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    remove_credential_store()
    studio, project = studio_on(make_client, tmp_path)

    response = register(studio, HANDLE, CANARY)

    assert (response.status_code, error_kind(response)) == (503, "trusted_store_unavailable")
    assert response.json()["error"]["message"]
    assert not leaks(response.text + caplog.text)
    assert listed(studio) == {"store_available": False, "handles": []}
    assert not [path for path, text in everything_under(project).items() if CANARY in text]
    assert studio.get("/api/studio").status_code == 200


def test_without_a_usable_credential_store_messages_still_reach_the_agent(
    start_server: StartServer, tmp_path: Path
) -> None:
    remove_credential_store()
    project = make_project(tmp_path / "project")
    agent = FakeAgent()
    studio = start_server(project, agent)

    response = send(studio.http, "Draw a lighthouse")

    assert response.status_code == 202
    assert agent.reply().request.text == "Draw a lighthouse"
