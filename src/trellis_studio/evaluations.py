"""Operator-approved evaluation extensions to a workflow's original rubric.

Loam's original rubric stays literal. Trellis records which observations the operator approved as
extensions of a change (`.trellis/evaluations.json`) and derives the effective rubric from the original and those
records, plus local summaries over existing answers. Eligibility is checked against a fresh reader
snapshot when the operator approves: only a completed change with no child anywhere in the project takes additions.

A change with retained subjects gets an ordinary Observe of the additions alone. An unrendered change instead keeps
its reviewed first Execute (full scoring, count) as `pending`, even when the service refuses it, until a run attached
to that Execute has an observation to adopt or the operator discards an unsuccessful request.
"""

import asyncio
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from loam.client import Client, Refused
from loam.models import Change, Rubric, Subject, Summary
from loam.reader import Reader, ReaderError
from loam.validation import validate_rubric
from pydantic import BaseModel, ConfigDict

from trellis_studio.api import FirstExecution
from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.drafts import protect
from trellis_studio.errors import InvalidAction
from trellis_studio.tabs import IndexProblem

Json = dict[str, Any]

CHANGED = "The retained samples of this workflow changed. Review the evaluations again."


class _Entry(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    observations: list[str] = []
    summaries: list[Summary] = []
    pending: FirstExecution | None = None


class _Index(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    changes: dict[str, _Entry] = {}


def _dump(rubric: Rubric) -> Json:
    return rubric.model_dump(mode="json")


def _extend(base: Json, extra: Json) -> None:
    """Add the questions and summaries of `extra` whose ids `base` does not have. The original wins a conflict."""
    for key in ("questions", "summaries"):
        known = {item["id"] for item in base[key]}
        base[key].extend(item for item in extra[key] if item["id"] not in known)


class Evaluations:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.record = root / ".trellis" / "evaluations.json"
        self.guard = threading.Lock()

    # ---- storage ----

    def _load(self) -> _Index:
        """The stored index. A missing file means none; an unreadable one raises `IndexProblem` and is not replaced."""
        if not self.record.exists():
            return _Index()
        try:
            return _Index.model_validate_json(self.record.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise IndexProblem(self.record, "evaluations") from error

    def _edit(self, change: str, mutate: Callable[[_Entry], None]) -> None:
        """Apply `mutate(entry)` to a fresh copy of the stored entry and save, so no update is lost."""
        with self.guard:
            index = self._load()
            entry = index.changes.setdefault(change, _Entry())
            mutate(entry)
            write_json_atomically(self.record, index)

    # ---- projection ----

    def project(self, reader: Reader, changes: list[Change]) -> dict[str, Json]:
        """Attach reviewed criteria and settle a first execution from its own observation."""
        try:
            index = self._load()
        except IndexProblem as problem:
            return {
                change.id: dict(effective=_dump(change.rubric), warning=str(problem), observations=[], subjects=[])
                for change in changes
            }
        return {change.id: self._view(reader, change, index) for change in changes}

    def _view(self, reader: Reader, change: Change, index: _Index) -> Json:
        view, settled = self._assess(reader, change, index.changes.get(change.id) or _Entry())
        if settled:
            self._settle(change.id, *settled)
        return view

    def _settle(self, change: str, run: str, observation: str | None) -> None:
        def mutate(entry: _Entry) -> None:
            if entry.pending is None or entry.pending.run != run:
                return
            if observation is None:
                entry.pending = entry.pending.model_copy(update={"run": None})
                return
            if observation not in entry.observations:
                entry.observations.append(observation)
            entry.pending = None

        self._edit(change, mutate)

    def _assess(self, reader: Reader, change: Change, entry: _Entry) -> tuple[Json, tuple[str, str | None] | None]:
        """The evaluation view of `change` and, when a pending run resolved, `(run, adopted observation or None)`."""
        runs = reader.runs(change.id)
        observations = list(entry.observations)
        pending = entry.pending
        settled: tuple[str, str | None] | None = None
        if pending and pending.run:
            run = pending.run
            attached = [o.id for o in reader.observations() if o.source_run == run]
            if attached:
                if attached[0] not in observations:
                    observations.append(attached[0])
                settled, pending = (run, attached[0]), None
            elif any(r.id == run and not r.unfinished for r in runs):
                # The render ended before any scoring began, so the reviewed request is open again.
                settled, pending = (run, None), pending.model_copy(update={"run": None})

        effective = _dump(change.rubric)
        missing = 0
        for identifier in observations:
            try:
                _extend(effective, _dump(reader.observation(identifier).rubric))
            except ReaderError:
                missing += 1

        questions = {q["id"] for q in effective["questions"]}
        for summary in entry.summaries:
            if summary.question in questions:
                effective["summaries"].append(summary.model_dump(mode="json"))
        subjects: list[Subject] = []
        for current in reversed(runs):  # draw order
            if current.unfinished or pending:
                continue
            lost = set(reader.files(current.id).missing)
            subjects.append(Subject(kind="run", id=current.id))
            subjects += [Subject(kind="sample", id=s.id) for s in current.samples if s.outcome == "completed"]
            subjects += [Subject(kind="output", id=o.id) for o in current.outputs if o.id not in lost]

        blocked: str | None = None
        children = reader.children(change.id)
        if change.outcome != "completed" or not reader.has_artifact(change.id):
            blocked = "Only a completed workflow with its retained workflow file can take more evaluations."
        elif children:
            blocked = f"{children[0].id} continues this workflow. Start a new branch from here for further evaluations."
        elif pending and pending.run:
            blocked = "The first render with these evaluations has no confirmed outcome."

        view: Json = {
            "effective": effective,
            "observations": observations,
            "subjects": [s.model_dump(mode="json") for s in subjects],
            "blocked": blocked,
            "warning": (
                f"{missing} approved evaluation record(s) could not be read, so the effective rubric omits them."
                if missing
                else None
            ),
            "pending": pending.model_dump(mode="json", exclude_unset=True) if pending else None,
        }
        return view, settled

    # ---- approval ----

    async def add(self, client: Client, args: Json, limits: Json) -> str:
        """Approve additions to `args["change"]` and return the accepted ID: an Observe, or the first Execute."""
        # Studio serializes commands. Projection can still settle runs, so disk updates
        # re-read under the same file guard as settlement.
        change, view, unfinished = await asyncio.to_thread(self._check, args)
        if unfinished:
            # Like mark_interruptions, only accept work seen unfinished both before and after checking ownership.
            active = {item["id"] for item in await client.activity(str(self.root))}
            if unfinished & active:
                raise InvalidAction("Wait for the active render to finish before adding evaluations.")
            change, view, remaining = await asyncio.to_thread(self._check, args)
            if remaining != unfinished:
                raise InvalidAction(CHANGED)
        rubric = args["rubric"]
        additions: Json = {}
        for key in ("questions", "summaries"):
            known = {item["id"] for item in view["effective"][key]}
            additions[key] = [item for item in rubric.get(key, []) if item["id"] not in known]
        if not any(additions.values()):
            raise Refused([{"field": "rubric", "message": "Add at least one question or summary."}])
        project = str(self.root)
        if not view["subjects"]:
            count = args.get("count")
            if not count:
                raise InvalidAction("Review the sample count for the first render.")
            request = FirstExecution.model_validate(dict(request_id=str(uuid.uuid4()), count=count, rubric=rubric))
            self._edit(change.id, lambda entry: setattr(entry, "pending", request))
            initial = change.submission.execution
            inputs = initial.model_dump(mode="json")["inputs"] if initial else {}
            execution = {"count": count, "inputs": inputs, "scoring": rubric}
            accepted = await client.execute(project, {"change": change.id, "execution": execution, "limits": limits})
            run = accepted["id"]
            self._edit(change.id, lambda entry: setattr(entry, "pending", request.model_copy(update={"run": run})))
            return str(run)

        if args.get("count") is not None:
            raise Refused([{"field": "count", "message": "Existing samples do not need a render count."}])
        # A new reduction of an inherited question needs only the answers already recorded.
        new = {q["id"] for q in additions["questions"]}
        local = [s for s in additions["summaries"] if s["question"] not in new]
        additions["summaries"] = [s for s in additions["summaries"] if s["question"] in new]
        summaries: list[Summary] = []
        if local:
            errors: list[dict[str, str]] = []
            validate_rubric({"questions": view["effective"]["questions"], "summaries": local}, "rubric", errors)
            if errors:
                raise Refused(errors)
            summaries = [Summary.model_validate(s) for s in local]
        observation = None
        if new:
            scopes = {q.get("scope", "sample") for q in additions["questions"]}
            subjects = [s for s in args["subjects"] if s["kind"] in scopes]
            if scopes - {s["kind"] for s in subjects}:
                raise InvalidAction("No retained subject matches one of the added questions.")
            accepted = await client.observe(project, {"subjects": subjects, "rubric": additions, "limits": limits})
            observation = str(accepted["id"])

        def save(entry: _Entry) -> None:
            if observation:
                entry.observations.append(observation)
            entry.summaries.extend(summaries)

        self._edit(change.id, save)
        return observation or change.id

    async def discard(self, client: Client, args: Json) -> None:
        """Drop an unsuccessful request even if the basis has since acquired children."""
        change, run = args["change"], args["run"]
        if run and any(item["id"] == run for item in await client.activity(str(self.root))):
            raise InvalidAction("The first render is active. Wait until it finishes.")

        def clear(entry: _Entry) -> None:
            pending = entry.pending
            if not pending or pending.request_id != args["request_id"] or pending.run != run:
                raise InvalidAction("The evaluation request changed. Refresh before discarding it.")
            if run:
                # Confirm interruption after the ownership check, while serialized with observation settlement.
                reader = Reader(self.root, snapshot=True)
                if not any(r.id == run and r.unfinished for r in reader.runs(change)) or any(
                    o.source_run == run for o in reader.observations()
                ):
                    raise InvalidAction("The first render changed. Refresh before discarding the request.")
            entry.pending = None

        await asyncio.to_thread(self._edit, change, clear)

    def current(self, identifier: str) -> tuple[Change, Json]:
        """Revalidate against a fresh snapshot: the change, its evaluation view and the protected rubric."""
        return self._current(Reader(self.root, snapshot=True), identifier)

    def _current(self, reader: Reader, identifier: str) -> tuple[Change, Json]:
        try:
            change = reader.change(identifier)
        except ReaderError as error:
            raise InvalidAction("This workflow is no longer in the project. Refresh and try again.") from error
        view = self._view(reader, change, self._load())
        if view["warning"]:
            raise InvalidAction(view["warning"])
        return change, view

    def _check(self, args: Json) -> tuple[Change, Json, set[str]]:
        reader = Reader(self.root, snapshot=True)
        change, view = self._current(reader, args["change"])
        if view["blocked"]:
            raise InvalidAction(view["blocked"])
        protect(view["effective"], args["rubric"])
        shown = [(s["kind"], s["id"]) for s in args["subjects"]]
        if len(shown) != len(set(shown)) or set(shown) != {(s["kind"], s["id"]) for s in view["subjects"]}:
            raise InvalidAction(CHANGED)
        return change, view, {r.id for r in reader.runs(change.id) if r.unfinished}
