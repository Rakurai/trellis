"""Workflow bindings from the installed adapter: reliable scalar fields and a lock from one managed sample.

Evidence comes only through the Loam reader. Reading a graph or resolving a control value is the adapter's work."""

import asyncio
import json
from pathlib import Path
from typing import Any

from loam.adapter import WorkflowEditor, load
from loam.client import Refused
from loam.models import PathRef
from loam.reader import Reader, ReaderError

from trellis_studio.api import SampleLock, ScalarFields
from trellis_studio.drafts import execution
from trellis_studio.errors import InvalidAction

Json = dict[str, Any]


def _json(reader: Reader, path: str) -> Json:
    value = json.loads(Path(reader.resolve(path).absolute).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("not an object")
    return value


def _controls(reader: Reader, path: str | None) -> Json:
    return {} if path is None else _json(reader, path)


def _scalars(root: Path, change: str) -> tuple[str, Json, Json, Json] | str:
    """The adapter name, project settings, retained graph and effective controls, or why they are unavailable."""
    reader = Reader(root, snapshot=True)
    record = reader.change(change)
    if record.artifact is None or not reader.has_artifact(change):
        return "This workflow has no retained graph."
    try:
        graph, controls = _json(reader, record.artifact), _controls(reader, record.controls)
    except (OSError, ValueError, ReaderError):
        return "The retained graph or its controls cannot be read."
    return reader.project.adapter, reader.project.settings, graph, controls


async def scalar_fields(root: Path, change: str) -> ScalarFields:
    try:
        found = await asyncio.to_thread(_scalars, root, change)
    except ReaderError as exc:
        raise InvalidAction("This workflow is unavailable.") from exc
    if isinstance(found, str):
        return ScalarFields(fields=[], warning=found)
    name, settings, graph, controls = found
    try:
        adapter = await asyncio.to_thread(load, name)
    except Refused:
        return ScalarFields(fields=[], warning="The workflow adapter is unavailable. Use JSON Patch instead.")
    if not isinstance(adapter, WorkflowEditor):
        return ScalarFields(fields=[], warning="This adapter cannot list exact fields.")
    fields, warning = await adapter.scalar_fields(settings, graph, controls)
    return ScalarFields.model_validate({"fields": fields, "warning": warning})


def _inputs(reader: Reader, *sources: dict[str, Any]) -> Json:
    """Effective input bindings, later sources overriding earlier ones, each file readable."""
    merged: dict[str, Any] = {}
    for source in sources:
        merged.update(source)
    found: Json = {}
    for name, binding in merged.items():
        refs = binding if isinstance(binding, list) else [binding]
        for ref in refs:
            assert isinstance(ref, PathRef)
            where = Path(ref.path) if ref.location == "external" else Path(reader.resolve(ref.path).absolute)
            if not where.is_file():
                raise InvalidAction(f"Input {name} is unavailable, so its settings cannot be locked.")
        dumped = [r.model_dump(mode="json") for r in refs]
        found[name] = dumped if isinstance(binding, list) else dumped[0]
    return found


def lock_sample(root: Path, args: Json, draft: Json) -> Json:
    """The ordinary `draft` prepared to repeat one managed sample: its effective inputs and fixed randomness.

    Raises `InvalidAction` for an unknown, unrelated or insufficiently recorded sample."""
    try:
        reader = Reader(root, snapshot=True)
        change = reader.change(args["change"])
        run = reader.sample_run(args["sample"])
        output = reader.output(args["output"])
        if draft.get("parent") != change.id or run.change != change.id:
            raise InvalidAction("This sample does not belong to the workflow being edited.")
        if output.sample != args["sample"] or output not in run.outputs:
            raise InvalidAction("This picture was not produced by the selected sample.")
        sample = reader.sample(args["sample"])
        if change.artifact is None or not reader.has_artifact(change.id):
            raise InvalidAction("This workflow has no retained graph.")
        inputs = _inputs(reader, change.submission.inputs, run.inputs)
        graph = _json(reader, reader.submitted_file(sample.id).path)
        controls = _controls(reader, change.controls)
    except InvalidAction:
        raise
    except (ReaderError, OSError, ValueError, StopIteration) as exc:
        raise InvalidAction("The sample's recorded settings cannot be read, so it cannot be locked.") from exc
    adapter = load(reader.project.adapter)
    if not isinstance(adapter, WorkflowEditor):
        raise InvalidAction("This adapter cannot lock sample settings.")
    try:
        locked = adapter.lock_controls(graph, controls, sample.submitted)
    except ValueError as exc:
        raise InvalidAction(str(exc) or "The sample does not record enough to lock its settings.") from exc
    previous = draft.get("execution") or execution()
    count = previous.get("count", 1)
    lock = SampleLock.model_validate(
        {
            "sample": sample.id,
            "run": run.id,
            "output": output.id,
            "path": output.path,
            "inputs": inputs,
            "controls": locked,
            "prior_inputs": draft.get("inputs", {}),
            "prior_overrides": previous.get("inputs", {}),
            "prior_controls": draft.get("controls", {}),
            "prior_count": count if type(count) is int else int(count) if str(count).isdigit() else 1,
        }
    )
    dumped = lock.model_dump(mode="json", exclude_unset=True)
    return {
        **draft,
        "lock": dumped,
        "inputs": {**draft.get("inputs", {}), **inputs},
        "controls": dumped["controls"],
        "execution": {**previous, "count": 1, "inputs": {}},
    }
