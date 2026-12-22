"""Helpers for tests of the open card and the run it starts: the agent writes a card, the operator submits it."""

from pathlib import Path
from typing import Any

import httpx

from clo_support import wait_until
from conftest import git
from fake_agent import FakeAgent
from studio_server import Studio
from thread_support import attach, branch_path, entries, send
from trellis_studio.agent.operations import OperationResult

GOAL = {
    "axes": [{"name": "red", "description": "The image looks red", "weight": 1}],
    "required_elements": [{"name": "a lighthouse"}],
}


def card_arguments(**fields: object) -> dict[str, object]:
    return {
        "kind": "change",
        "change": "Make it red",
        "context": "",
        "sample_count": None,
        "goal": GOAL,
        "files": [],
        "rows": None,
        **fields,
    }


def agent_writes(
    studio: Studio, agent: FakeAgent, arguments: dict[str, object], branch: str = "main"
) -> OperationResult:
    """The operator sends a message and the agent answers by writing the card. The reply is finished on return."""
    number = len(agent.requests) + 1
    assert send(studio.http, "Please prepare this", branch).status_code == 202
    reply = agent.reply(number)
    result = reply.call("write_card", arguments)
    reply.complete()
    wait_until(lambda: entries(studio.http, branch)[-1]["state"] == "completed", "the reply to finish")
    return result


def card_view(http: httpx.Client, branch: str = "main") -> dict[str, Any]:
    """The branch's open card and what its last run said: `GET /api/project/branches/{branch}/card`."""
    response = http.get(f"{branch_path(branch)}/card")
    response.raise_for_status()
    body: dict[str, Any] = response.json()
    return body


def open_card(http: httpx.Client, branch: str = "main") -> dict[str, Any] | None:
    card: dict[str, Any] | None = card_view(http, branch)["open"]
    return card


def new_commits(project: Path, branch: str = "main") -> int:
    """The commits `branch` holds beyond the project's setup commit, counted in Git and read as no card."""
    return int(git(project, "rev-list", "--count", branch)) - 1


def submit(http: httpx.Client, branch: str = "main") -> httpx.Response:
    return http.post(f"{branch_path(branch)}/card/submit")


def wait_for_state(http: httpx.Client, state: str | None, branch: str = "main") -> dict[str, Any] | None:
    """Wait for the open card to be in `state` (None: gone) and return it."""

    def reached() -> bool:
        card = open_card(http, branch)
        return card is None if state is None else card is not None and card["state"] == state

    wait_until(reached, f"the open card to be {state}")
    return open_card(http, branch)


def draft_arguments(**fields: object) -> dict[str, object]:
    """`write_card` arguments for a change draft. `rows` null seeds the rubric rows from the branch tip, or keeps the
    rows the draft already has."""
    return {
        "kind": "change",
        "change": "Make it red",
        "context": "",
        "sample_count": None,
        "goal": None,
        "files": [],
        "rows": None,
        **fields,
    }


def edit_draft(http: httpx.Client, body: dict[str, object], branch: str = "main") -> httpx.Response:
    """The operator's edit of the draft: `PUT /api/project/branches/{branch}/card`, the whole form as it now reads."""
    return http.put(f"{branch_path(branch)}/card", json=body)


def row_ids(card: dict[str, Any]) -> list[tuple[str, str]]:
    """The draft's rows as (question id, row kind id)."""
    return [(row["question_id"], row["kind_id"]) for row in card["rows"]]


def validate_draft(http: httpx.Client, branch: str = "main") -> httpx.Response:
    """Optimus's verdict on the draft as it is saved: `POST /api/project/branches/{branch}/card/validate`."""
    return http.post(f"{branch_path(branch)}/card/validate")


def form_of(card: dict[str, Any], **changes: object) -> dict[str, object]:
    """The draft as the form would send it back, with `changes` laid over it."""
    rows = [
        {key: row[key] for key in ("question_id", "kind_id", "text", "value", "every_image")} for row in card["rows"]
    ]
    form: dict[str, object] = {
        "change": card["change"],
        "context": card["context"],
        "sample_count": card["sample_count"],
        "files": card["files"],
        "rows": rows,
    }
    return {**form, **changes}


def uploaded(studio: Studio, project: Path, *names: str) -> list[tuple[str, str]]:
    """Upload one file per name; each is its attachment id and the path the studio keeps it at, which is the caller
    source path a request names."""
    found = []
    for name in names:
        identifier = attach(studio.http, name.encode(), name).json()["id"]
        path = project / ".git/trellis-studio/attachments" / identifier / name
        assert path.is_file()
        found.append((identifier, str(path)))
    return found
