"""Project evidence for the Studio browser and agent, read only through the Loam reader.

`evidence` returns every change newest first as a flat JSON-ready dict: the Contract 1
Change plus effective controls, basis eligibility, runs, observations and the combined
current view. Artifact text and full submitted graphs are not included; the browser asks
for them when needed. Nothing here reads Loam storage directly; the only file opened is
the controls file the reader names. Anything the reader could not load is reported, never
dropped silently.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Any

from loam.adapter import MediaFacts
from loam.models import Answer, Change, Observation, Question, Rubric, Run, Subject, Summary
from loam.reader import Reader, ReaderError
from pydantic import TypeAdapter, ValidationError

from trellis_studio.evaluations import Evaluations

Json = dict[str, Any]
_FACTS = TypeAdapter(MediaFacts)


def evidence(
    project: Path | Reader, errors: list[str] | None = None, evaluations: Evaluations | None = None
) -> list[Json]:
    """Every change in `project`, newest first, with its evidence attached.

    One snapshot reader loads each record file once. Unreadable records and per-change
    failures are appended to `errors` as one-line messages when it is given.
    Raises `ReaderError` when the project manifest cannot be opened.
    """
    problems: list[str] = errors if errors is not None else []
    reader = Reader(project, snapshot=True) if isinstance(project, Path) else project
    items: list[Json] = []
    comparisons: list[tuple[Question, Summary]] = []
    changes = reader.changes()
    views = evaluations.project(reader, changes) if evaluations else {}
    for change in changes:
        try:
            items.append(_change(reader, change, problems, comparisons, views.get(change.id)))
        except ReaderError as exc:
            problems.append(f"change {change.id}: {exc}")
    for problem in reader.problems:
        message = f"{problem.kind}: {problem.path or problem.id or ''} {problem.reason}".strip()
        if message not in problems:
            problems.append(message)
    return items


def mark_interruptions(root: Path, changes: list[Json], activity: list[Json]) -> None:
    """Only mark previously observed work still unfinished *after* a live ownership check."""
    active = {item["id"] for item in activity}
    reader = Reader(root, snapshot=True)
    for change in changes:
        for records, lookup in (
            ([change], reader.change),
            (change["runs"], reader.run),
            (change["observations"], reader.observation),
        ):
            for record in records:
                if record["unfinished"] and record["id"] not in active:
                    try:
                        if lookup(record["id"]).unfinished:
                            record.update(interrupted=True, queued=False)
                    except ReaderError:
                        continue


def file_paths(changes: list[Json]) -> set[str]:
    """Paths named by `changes`: project-relative and absolute forms of each, safe ones only."""
    found: set[str] = set()
    for change in changes:
        paths = change.get("paths")
        if not isinstance(paths, dict):
            continue
        for relative, absolute in paths.items():
            if not isinstance(relative, str) or not isinstance(absolute, str):
                continue
            if not PurePosixPath(absolute).is_absolute() or ".." in PurePosixPath(absolute).parts:
                continue
            if not PurePosixPath(relative).is_absolute() and not _safe_relative(relative):
                continue
            found.add(relative)
            found.add(absolute)
    return found


# ---- change ----------------------------------------------------------------


def _change(
    reader: Reader,
    change: Change,
    errors: list[str],
    comparisons: list[tuple[Question, Summary]],
    evaluation: Json | None,
) -> Json:
    item: Json = change.model_dump(mode="json")
    runs = reader.runs(change.id)
    observations = reader.observations(change=change.id)
    item["unfinished"] = change.unfinished
    item["queued"] = _queued(change)
    item["artifact_present"] = reader.has_artifact(change.id)
    item["eligible"] = reader.eligible_basis(change.id)
    item["effective_controls"] = _controls(reader, change, errors)
    initial = change.submission.execution
    base = item["submission"]["inputs"]
    item["repeat_inputs"] = base | (item["submission"]["execution"]["inputs"] if initial else {})
    item["runs"] = [_run(reader, run) for run in runs]
    item["observations"] = [_observation(o) for o in observations]
    basis = change.rubric
    if evaluation:
        item["evaluation"] = evaluation
        basis = Rubric.model_validate(evaluation["effective"])
    item["combined"] = _combined(reader, basis, runs, observations, comparisons)
    item["paths"] = _paths(reader, item)
    for run in item["runs"]:
        run["effective_inputs"] = base | run["inputs"]
        for sample in run["samples"]:
            # The full submitted graph is large and rarely read; only its seeds stay.
            sample["submitted_seeds"] = _seeds(sample.pop("submitted"))
    return item


def _queued(record: Change | Run | Observation) -> bool:
    """Accepted but not begun: nothing has started and nothing has ended."""
    return record.unfinished and record.started_at is None


def _controls(reader: Reader, change: Change, errors: list[str]) -> Json:
    if change.controls is None:
        return {}
    try:
        value = json.loads(Path(reader.resolve(change.controls).absolute).read_text(encoding="utf-8"))
    except (ReaderError, OSError, ValueError) as exc:
        errors.append(f"change {change.id}: controls file {change.controls} unreadable ({type(exc).__name__})")
        return {}
    if not isinstance(value, dict):
        errors.append(f"change {change.id}: controls file {change.controls} is not an object")
        return {}
    return value


def _seeds(submitted: Json) -> dict[str, str]:
    """Seed values in a submitted graph by dotted path, as text so large values stay exact."""
    found: dict[str, str] = {}

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                walk(inner, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, inner in enumerate(value):
                walk(inner, f"{path}.{index}" if path else str(index))
        elif value is not None and "seed" in path.lower():
            found[path] = value if isinstance(value, str) else json.dumps(value)

    walk(submitted, "")
    return found


# ---- runs ------------------------------------------------------------------


def _run(reader: Reader, run: Run) -> Json:
    item: Json = run.model_dump(mode="json")
    files = reader.files(run.id)
    missing = set(files.missing)
    by_sample: dict[str, list[str]] = {}
    media = {sample.id: sample.facts.get("media") for sample in run.samples}
    for output, dumped in zip(run.outputs, item["outputs"], strict=True):
        dumped["present"] = output.id not in missing
        measured = media.get(output.sample)
        if isinstance(measured, dict) and output.path in measured:
            try:
                facts = _FACTS.validate_python(measured[output.path], strict=False)
            except ValidationError:
                pass  # Older adapters could store unrelated values in this open field.
            else:
                dumped["media"] = _FACTS.dump_python(facts, mode="json")
        by_sample.setdefault(output.sample, []).append(output.id)
    for sample in item["samples"]:
        sample["outputs"] = by_sample.get(sample["id"], [])
    item["unfinished"] = run.unfinished
    item["queued"] = _queued(run)
    item["late_files"] = list(files.unrecorded)
    item["missing_outputs"] = list(files.missing)
    item["counts"] = {
        "requested": run.requested,
        "completed": sum(1 for s in run.samples if s.outcome == "completed"),
        "failed": sum(1 for s in run.samples if s.outcome == "failed"),
        "unfinished": sum(1 for s in run.samples if s.outcome is None),
        "outputs": len(run.outputs),
        "missing_outputs": len(files.missing),
    }
    return item


# ---- observations ----------------------------------------------------------


def _observation(observation: Observation) -> Json:
    """Add what the record alone leaves implicit: unfinished and queued state, unanswered pairs."""
    item: Json = observation.model_dump(mode="json")
    answered = {(a.subject.kind, a.subject.id, a.question) for a in observation.answers}
    item["unfinished"] = observation.unfinished
    item["queued"] = _queued(observation)
    item["unanswered"] = [
        {"subject": subject.model_dump(mode="json"), "question": question.id}
        for question in observation.rubric.questions
        for subject in observation.subjects
        if subject.kind == question.scope and (subject.kind, subject.id, question.id) not in answered
    ]
    return item


# ---- combined current view -------------------------------------------------


def _subjects(runs: list[Run]) -> dict[str, list[Subject]]:
    """Every run, sample and output the change owns, by scope, in draw order."""
    chronological = list(reversed(runs))  # the reader lists newest first
    return {
        "run": [Subject(kind="run", id=r.id) for r in chronological],
        "sample": [Subject(kind="sample", id=s.id) for r in chronological for s in r.samples],
        "output": [Subject(kind="output", id=o.id) for r in chronological for o in r.outputs],
    }


def _combined(
    reader: Reader,
    basis: Rubric,
    runs: list[Run],
    observations: list[Observation],
    comparisons: list[tuple[Question, Summary]],
) -> list[Json]:
    """Latest available answer per subject and question, never counting a retry twice.

    One entry per distinct question definition (grouped once by `Reader.match`) across the
    change's rubric and every observation of its subjects. Rows come from `Reader.latest`;
    newer unavailable answers stay visible, and an absent answer is never reported as zero
    or false. Each distinct summary appears once on its question's entry.
    """
    rubrics: list[Rubric] = [basis, *(o.rubric for o in observations)]
    owner = {a.id: o.id for o in observations for a in o.answers}
    scoped = _subjects(runs)

    entries: list[Question] = []
    local: list[dict[str, int]] = []  # per rubric: local question id -> entry index
    for rubric in rubrics:
        slots: dict[str, int] = {}
        for question in rubric.questions:
            slot = next((i for i, known in enumerate(entries) if reader.match(known, question)), None)
            if slot is None:
                entries.append(question)
                slot = len(entries) - 1
            slots[question.id] = slot
        local.append(slots)

    combined: list[Json] = []
    for index, question in enumerate(entries):
        subjects = scoped[question.scope]
        picked = {a.subject: a for a in reader.latest(question, subjects)}
        later: dict[Subject, list[Answer]] = {}
        for answer in reader.newer_unavailable(question, subjects):
            later.setdefault(answer.subject, []).append(answer)
        rows: list[Json] = [
            {
                "subject": subject.model_dump(mode="json"),
                "state": "value" if subject in picked else "unavailable" if subject in later else "unanswered",
                "answer": _answer(picked[subject], owner) if subject in picked else None,
                "newer_unavailable": [_answer(a, owner) for a in later.get(subject, [])],
            }
            for subject in subjects
        ]
        combined.append(
            {
                "question": question.model_dump(mode="json"),
                "question_ids": [qid for slots in local for qid, slot in slots.items() if slot == index],
                "scope": question.scope,
                "subjects": rows,
                "coverage": {
                    "total": len(subjects),
                    "available": len(picked),
                    "missing": len(subjects) - len(picked),
                },
                "summaries": [],
            }
        )

    seen: set[int] = set()
    for rubric, slots in zip(rubrics, local, strict=True):
        for summary in rubric.summaries:
            slot = slots.get(summary.question)
            if slot is None:
                continue
            question = entries[slot]
            key = next(
                (
                    i
                    for i, (q, s) in enumerate(comparisons)
                    if reader.match(q, question) and reader.match_summary(s, summary)
                ),
                len(comparisons),
            )
            if key in seen:
                continue
            if key == len(comparisons):
                comparisons.append((question, summary))
            seen.add(key)
            row = _summarize(reader, rubric, summary.id, scoped[question.scope], combined[slot])
            row["comparison"] = key
            combined[slot]["summaries"].append(row)
    return combined


def _answer(answer: Answer, owner: dict[str, str]) -> Json:
    item: Json = answer.model_dump(mode="json")
    item["observation"] = owner.get(answer.id)
    return item


def _summarize(reader: Reader, rubric: Rubric, summary_id: str, subjects: list[Subject], entry: Json) -> Json:
    chosen = [row["answer"]["id"] for row in entry["subjects"] if row["answer"] is not None]
    definition = next(s for s in rubric.summaries if s.id == summary_id)
    item: Json = {"definition": definition.model_dump(mode="json")}
    try:
        item["result"] = reader.summarize(rubric, summary_id, subjects, chosen).model_dump(mode="json")
    except ReaderError as exc:
        item["result"] = None
        item["error"] = str(exc)
    return item


# ---- paths -----------------------------------------------------------------


def _safe_relative(path: str) -> bool:
    p = PurePosixPath(path)
    return bool(path) and not p.is_absolute() and ".." not in p.parts


def _paths(reader: Reader, item: Json) -> dict[str, str]:
    """Map each path the change names (relative to the project, or absolute) to its absolute form."""
    named: list[str] = []
    for key in ("artifact", "controls"):
        if isinstance(item.get(key), str):
            named.append(item[key])
    named.extend(c["path"] for c in item["companions"])
    source = item["submission"]["source"].get("path")
    if isinstance(source, str):
        named.append(source)
    _walk_refs(item["submission"], named)
    _walk_refs(item["rubric"], named)
    for observation in item["observations"]:
        _walk_refs(observation["rubric"], named)
    for run in item["runs"]:
        _walk_refs(run["inputs"], named)
        named.extend(o["path"] for o in run["outputs"])
        named.extend(run["late_files"])
        for sample in run["samples"]:
            # Submitted graphs and facts may name retained files under the change.
            _walk_strings(sample["submitted"], named)
            _walk_strings(sample["facts"], named)
        _walk_strings(run["settings"], named)

    paths: dict[str, str] = {}
    root = reader.root
    for path in dict.fromkeys(named):
        if PurePosixPath(path).is_absolute():
            if ".." not in PurePosixPath(path).parts:
                paths[path] = path
            continue
        if not _safe_relative(path):
            continue
        absolute = root / path
        try:
            if not absolute.resolve().is_relative_to(root):
                continue
        except OSError:
            continue
        paths[path] = str(absolute)
    return paths


def _walk_refs(value: Any, out: list[str]) -> None:
    """Collect `{location, path}` references anywhere in a record fragment."""
    if isinstance(value, dict):
        if set(value) == {"location", "path"} and isinstance(value["path"], str):
            out.append(value["path"])
        else:
            for child in value.values():
                _walk_refs(child, out)
    elif isinstance(value, list):
        for child in value:
            _walk_refs(child, out)


def _walk_strings(value: Any, out: list[str]) -> None:
    """Collect retained-file strings (`changes/...`) and path references from domain data."""
    _walk_refs(value, out)
    if isinstance(value, str):
        if value.startswith("changes/"):
            out.append(value)
    elif isinstance(value, dict):
        for child in value.values():
            _walk_strings(child, out)
    elif isinstance(value, list):
        for child in value:
            _walk_strings(child, out)
