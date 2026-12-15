"""Helpers for tests in which the agent calls its operations.

Inputs and expectations are plain JSON stated here, independent of the studio's own models.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import httpx

from conftest import git, make_project
from fake_agent import FakeAgent, FakeReply
from proposal_support import FakeNodeTypes, prompt_check, style_target, workflow_text
from studio_server import Studio
from thread_support import send
from trellis_studio.node_types import NodeTypeSource

StartServer = Callable[..., Studio]


@dataclass
class Session:
    """A studio with one reply in flight, whose agent can call its operations."""

    studio: Studio
    reply: FakeReply
    project: Path

    @property
    def http(self) -> httpx.Client:
        return self.studio.http


def start_session(start_server: StartServer, root: Path, node_types: NodeTypeSource | None) -> Session:
    """A project, a studio using `node_types` (None leaves them unavailable) and a reply in flight."""
    project = make_project(root / "project")
    agent = FakeAgent()
    studio = start_server(project, agent, node_types)
    send(studio.http, "Draft a baseline")
    return Session(studio, agent.reply(), project)


def workflow_document(*, last_link_id: int = 1, last_node_id: int = 8) -> dict[str, object]:
    """A UI-format workflow: one titled image input feeding one saved output over link 1."""
    return {
        "last_node_id": last_node_id,
        "last_link_id": last_link_id,
        "nodes": [
            {
                "id": 4,
                "type": "LoadImage",
                "title": "Structure",
                "inputs": [],
                "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [1]}],
            },
            {"id": 8, "type": "SaveImage", "inputs": [{"name": "images", "type": "IMAGE", "link": 1}], "outputs": []},
        ],
        "links": [[1, 4, 0, 8, 0, "IMAGE"]],
    }


def draft_input(
    based_on: str | None = None,
    workflow: object | None = None,
    bindings: Iterable[tuple[str, str]] = (),
    checks: Iterable[dict[str, object]] = (),
    seeds: Iterable[int] = (),
    output_count: int | None = None,
    constraints: Iterable[str] = (),
) -> dict[str, object]:
    """What the agent passes to `draft_run_config`. A `workflow` of None keeps the version it revises."""
    return {
        "based_on": based_on,
        "workflow": workflow,
        "bindings": [{"reference_id": reference_id, "slot": slot} for reference_id, slot in bindings],
        "checks": list(checks),
        "seeds": list(seeds),
        "output_count": output_count,
        "constraints": list(constraints),
    }


def complete_draft(reference_id: str, based_on: str | None = None, workflow: object | None = None) -> dict[str, object]:
    """A draft that states everything `docs/model.md` asks for."""
    return draft_input(
        based_on=based_on,
        workflow=workflow if workflow is not None else workflow_document(),
        bindings=[(reference_id, "Structure")],
        checks=[prompt_check(), style_target()],
        seeds=[11, 12],
        output_count=2,
    )


def identifier(version: dict[str, object]) -> str:
    """The identifier of a version as a route returned it."""
    return str(version["id"])


def stored_workflow(project: Path, version_id: str) -> dict[str, object]:
    stored: dict[str, object] = json.loads(git(project, "show", f"{version_id}:workflows/baseline.json"))
    return stored


def refs(project: Path) -> dict[str, str]:
    """Every ref of the repository with the commit it holds."""
    listing = git(project, "for-each-ref", "--format=%(refname) %(objectname)")
    return dict(line.split(" ") for line in listing.splitlines())


__all__ = [
    "FakeAgent",
    "FakeNodeTypes",
    "Session",
    "complete_draft",
    "draft_input",
    "identifier",
    "refs",
    "start_session",
    "stored_workflow",
    "workflow_document",
    "workflow_text",
]
