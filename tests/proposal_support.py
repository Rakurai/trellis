"""Helpers shared by the proposal version and readiness tests.

Requests and expectations are plain JSON stated here, independent of the studio's own models and of the committed
example, so a symmetrical mistake in the implementation would still be caught.
"""

import json
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import httpx

from conftest import git
from run_config_support import workflow_document
from trellis_studio.completeness import NodeTypeAvailability, NodeTypesInstalled

VERSIONS = "/api/project/proposal/versions"
PROPOSAL_REF = "refs/trellis/proposal/integration"
WORKFLOW_FILE = "workflows/baseline.json"
RUN_CONFIG_FILE = "run-config.json"
INSTALLED = frozenset({"LoadImage", "SaveImage"})


@dataclass
class FakeNodeTypes:
    """The node type source boundary, answering what the test says is installed."""

    availability: NodeTypeAvailability = NodeTypesInstalled(INSTALLED)

    async def installed_node_types(self) -> NodeTypeAvailability:
        return self.availability


def workflow_text(slot_title: str = "Structure") -> str:
    """A UI-format workflow with its own distinctive formatting, so a stored copy is checked byte for byte."""
    document = workflow_document()
    nodes = document["nodes"]
    assert isinstance(nodes, list)
    nodes[0]["title"] = slot_title
    return json.dumps(document, indent=1)


def prompt_check() -> dict[str, object]:
    return {
        "id": "prompt-adherence",
        "label": "Follows the prompt",
        "kind": "required",
        "scope": "per_output",
        "measure": "prompt_adherence",
        "threshold": {"kind": "score", "value": 0.7, "direction": "at_least"},
        "evidence": "axis_score",
    }


def style_target() -> dict[str, object]:
    return {
        "id": "style-median",
        "label": "Median style match",
        "kind": "optional_target",
        "scope": "aggregate",
        "measure": "style_match",
        "threshold": {"kind": "score", "value": 0.6, "direction": "at_least"},
        "evidence": "axis_score",
    }


def save_body(
    workflow: str | None,
    bindings: Iterable[tuple[str, str]] = (),
    checks: Iterable[dict[str, object]] = (),
    seeds: Iterable[int] = (),
    output_count: int | None = None,
    constraints: Iterable[str] = (),
) -> dict[str, object]:
    """A save request. `workflow` None keeps the previous version's workflow. Bindings are (reference id, slot)."""
    return {
        "workflow": workflow,
        "bindings": [{"reference_id": reference_id, "slot": slot} for reference_id, slot in bindings],
        "checks": list(checks),
        "seeds": list(seeds),
        "output_count": output_count,
        "constraints": list(constraints),
    }


def complete_body(reference_id: str, workflow: str | None = None, seeds: Iterable[int] = (11, 12)) -> dict[str, object]:
    """Everything `docs/model.md` asks for, so the version is complete once its node types are known."""
    return save_body(
        workflow if workflow is not None else workflow_text(),
        bindings=[(reference_id, "Structure")],
        checks=[prompt_check(), style_target()],
        seeds=seeds,
        output_count=2,
    )


def save(studio: httpx.Client, body: dict[str, object]) -> httpx.Response:
    return studio.post(VERSIONS, json=body)


def saved(studio: httpx.Client, body: dict[str, object]) -> dict[str, object]:
    """The version a save returned, failing the test when the save was refused."""
    response = save(studio, body)
    assert response.status_code == 200, response.text
    version: dict[str, object] = response.json()["version"]
    return version


def version_ids(studio: httpx.Client) -> list[str]:
    response = studio.get(VERSIONS)
    assert response.status_code == 200, response.text
    return [entry["id"] for entry in response.json()["versions"]]


def stored_run_config(project: Path, version_id: str) -> dict[str, object]:
    """The run config exactly as the commit holds it, read with plain git."""
    stored: dict[str, object] = json.loads(git(project, "show", f"{version_id}:{RUN_CONFIG_FILE}"))
    return stored


def commit_unreadable_version(project: Path, run_config_text: str) -> str:
    """Advance the proposal ref with plain git to a commit whose run config is `run_config_text`."""
    parent = git(project, "rev-parse", PROPOSAL_REF)
    workflow = git(project, "rev-parse", f"{parent}:{WORKFLOW_FILE}")
    blob = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"],
        cwd=project,
        input=run_config_text,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    workflows = subprocess.run(
        ["git", "mktree"],
        cwd=project,
        input=f"100644 blob {workflow}\tbaseline.json\n",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    tree = subprocess.run(
        ["git", "mktree"],
        cwd=project,
        input=f"100644 blob {blob}\t{RUN_CONFIG_FILE}\n040000 tree {workflows}\tworkflows\n",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    commit = git(
        project, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit-tree", tree, "-p", parent, "-m", "bad"
    )
    git(project, "update-ref", PROPOSAL_REF, commit)
    return commit
