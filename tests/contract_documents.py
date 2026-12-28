"""Iteration, Exploration and History documents as Optimus's caller contract spells them, with the files they name.

Optimus's `docs/caller-contract.md` and `src/clo/models/caller.py` own the shapes; every key below is one of that
module's fields (`extra="forbid"`, so a key it does not declare would be refused).
`tests/fixtures/caller/iteration-more.json` is Optimus's own worked iteration. A `World` writes the files a document
names under a directory of its own, so the absolute paths in a document are real paths a loopback file route can
serve, refuse or find missing.
"""

import copy
import json
from pathlib import Path
from typing import Any

from fake_clo import PNG

FIXTURES = Path(__file__).parent / "fixtures" / "caller"
PLUGIN = {"plugin": "example-image", "revision": "3f9a1c2"}
WIDTH = {
    "question_id": "width",
    "text": "How wide is the image?",
    "kind_id": "width",
    "answer_type": "integer",
    "source": "run",
    "subject_scope": "output",
    "measurement": "width",
    "units": "pixels",
    "bounds": {"min": 0},
}
LIGHT = {
    "question_id": "light",
    "text": "Is the lighthouse visible?",
    "kind_id": "visible",
    "answer_type": "boolean",
    "source": "vlm",
    "subject_scope": "output",
}
TIMES = {"started_at": "2026-12-28T14:01:00Z", "ended_at": "2026-12-28T14:01:24Z"}


def branch_document(
    name: str,
    current: str | None = None,
    origin: tuple[str, str] | None = None,
    actions: tuple[str, ...] = ("change", "explore", "discard"),
) -> dict[str, Any]:
    """The contract's Branch: `from` names the branch and iteration it was made from, and is null for the first."""
    return {
        "name": name,
        "from": None if origin is None else {"branch": origin[0], "iteration": origin[1]},
        "current": current,
        "actions": list(actions),
    }


def project_document(
    path: Path, branches: list[dict[str, Any]], default: str = "main", **fields: Any
) -> dict[str, Any]:
    """The contract's Project, the answer of `status` and `start`: `watch` is an absolute path and `running` null."""
    return {
        "project": str(path),
        "plugin": "example-image",
        "initial_artifact": None,
        "watch": str(path / ".clo" / "watch"),
        "default_branch": default,
        "running": None,
        "branches": branches,
        **fields,
    }


def worked_iteration() -> dict[str, Any]:
    """Optimus's own two-run iteration `i2`, unchanged: its paths name `/projects/portrait`, which does not exist."""
    document: dict[str, Any] = json.loads((FIXTURES / "iteration-more.json").read_text())
    return document


def same(actual: Any, expected: Any) -> bool:
    """Whether `actual` holds everything `expected` says: every key of an expected object, every item of an expected
    list in order and no more. Keys of `actual` that `expected` leaves out (an optional field the studio fills with its
    default) do not count against it."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and same(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(map(same, actual, expected))
    return bool(actual == expected and type(actual) is type(expected))


class World:
    """The files and documents of one project's work, under `root`."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def run(self, item: str, number: int, samples: list[dict[str, Any]], **fields: Any) -> dict[str, Any]:
        """A finished run of `item` whose samples name files; each file is written under the run's `output_dir`."""
        output_dir = self.root / "outputs" / item / f"r{number}"
        output_dir.mkdir(parents=True, exist_ok=True)
        for sample in samples:
            for name in sample["files"]:
                (output_dir / name).write_bytes(PNG)
        files = sum(len(sample["files"]) for sample in samples)
        run: dict[str, Any] = {
            "id": f"r{number}",
            "state": "finished",
            "phase": "recording",
            "output_dir": str(output_dir),
            "requested": len(samples),
            "realized": sum(1 for sample in samples if sample["files"]),
            "file_count": files,
            "samples": samples,
            "answers": [],
            "summaries": [],
            "usage": [],
            "error": None,
        }
        return {**run, **fields}

    def iteration(self, identifier: str, **fields: Any) -> dict[str, Any]:
        """A finished iteration with one run of one sample and one file `<id>.png`, an artifact written to disk, a
        question about width and a lesson. `fields` replace any key."""
        artifact = self.root / "artifacts" / identifier / "workflow.json"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text("{}")
        sample = {"number": 1, "files": [f"{identifier}.png"], "settings": {"seed": 1}}
        run = self.run(identifier, 1, [sample])
        run["answers"] = [{"question": "width", "file": f"{identifier}.png", "value": 640}]
        document: dict[str, Any] = {
            "branch": "main",
            "context": "",
            "questions": [WIDTH],
            "summaries": [],
            "sample_count": 1,
            "inputs": {},
            "controls": {},
            "id": identifier,
            "kind": "iteration",
            "previous": None,
            "state": "finished",
            **TIMES,
            "phase": "recording",
            "request": f"Change {identifier}",
            "change": {"summary": f"Edit {identifier}", "diff": "- a\n+ b"},
            "repairs": [],
            "artifact": str(artifact),
            "plugin": PLUGIN,
            "runs": [run],
            "usage": [],
            "lesson": f"Lesson of {identifier}",
            "error": None,
            "actions": ["branch", "integrate", "run"],
        }
        return {**document, **fields}

    def running(self, identifier: str, **fields: Any) -> dict[str, Any]:
        """An iteration still executing: no end, no lesson, a run with nothing realized yet."""
        waiting = {
            "id": "r1",
            "state": "running",
            "phase": "executing",
            "output_dir": str(self.root / "outputs" / identifier / "r1"),
            "requested": 2,
            "realized": 0,
            "file_count": 0,
            "samples": [],
            "answers": [],
            "summaries": [],
            "usage": [],
            "error": None,
        }
        return self.iteration(
            identifier,
            state="running",
            phase="executing",
            ended_at=None,
            reason="A cooler key light may help",
            runs=[waiting],
            lesson=None,
            actions=["stop"],
            **fields,
        )

    def failed(self, identifier: str, phase: str, cause: str, **fields: Any) -> dict[str, Any]:
        """An iteration that failed at `phase` for `cause`, with the phases before it kept as they were."""
        failure = self.run(identifier, 1, [], state="failed", phase=phase, error=cause, requested=2)
        return self.iteration(
            identifier, state="failed", phase=phase, runs=[failure], lesson=None, error=cause, actions=[], **fields
        )

    def stopped(self, identifier: str, phase: str, **fields: Any) -> dict[str, Any]:
        return self.iteration(
            identifier,
            state="stopped",
            phase=phase,
            runs=[],
            lesson=None,
            error="Stopped by the operator",
            actions=[],
            **fields,
        )

    def partial(self, identifier: str) -> dict[str, Any]:
        """Two requested samples: one made an image and a mask, one failed. The observer said false about the image
        and could not judge the mask; the width of each file was measured."""
        samples = [
            {"number": 1, "files": ["image.png", "mask.png"], "settings": {"seed": 811}},
            {"number": 2, "files": [], "settings": {"seed": 812}, "error": "Node 7 ran out of memory"},
        ]
        run = self.run(identifier, 1, samples)
        run["answers"] = [
            {"question": "width", "file": "image.png", "value": 1024},
            {"question": "width", "file": "mask.png", "value": 0},
            {"question": "light", "file": "image.png", "value": False},
            {"question": "light", "file": "mask.png", "unavailable": "Mask"},
        ]
        return self.iteration(identifier, questions=[WIDTH, LIGHT], sample_count=2, runs=[run])

    def unquestioned(self, identifier: str) -> dict[str, Any]:
        """An iteration whose rubric asks nothing: outputs and a lesson, no answers or summaries."""
        document = self.iteration(identifier, questions=[], lesson="The grain survives the upscale.")
        document["runs"][0]["answers"] = []
        return document

    def exploration(self, identifier: str, tries: list[dict[str, Any]], **fields: Any) -> dict[str, Any]:
        document: dict[str, Any] = {
            "branch": "main",
            "context": "",
            "questions": [WIDTH],
            "summaries": [],
            "sample_count": 1,
            "inputs": {},
            "controls": {},
            "goal": "Widen the image without losing the lighthouse",
            "scope": "The upscale stage",
            "max_tries": 4,
            "conditions": [],
            "id": identifier,
            "kind": "exploration",
            "state": "finished",
            **TIMES,
            "phase": "recording",
            "assessments": [],
            "target": None,
            "stop_reason": "The budget was spent",
            "start": None,
            "baseline": None,
            "tries": tries,
            "choices": [member["id"] for member in tries],
            "selected": None,
            "usage": [],
            "error": None,
            "actions": ["apply", "discard"],
        }
        return {**document, **fields}


def history(branch: str, items: list[dict[str, Any]], page: int = 1, next_page: int | None = None) -> dict[str, Any]:
    return {"branch": branch, "page": page, "next_page": next_page, "items": items}


def script(branches: dict[str, list[dict[str, Any]]], **more: Any) -> dict[str, Any]:
    """The `documents` script of the fake `clo`: pass it to `FakeClo.script(documents=...)`."""
    return copy.deepcopy({"branches": branches, **more})
