"""Project evidence for the Studio browser and agent, read only through the Loam reader.

`evidence` returns every change newest first as a flat JSON-ready dict: the Contract 1
Change plus effective controls, basis eligibility, runs, observations, the combined
current view and the exact artifact text. Nothing here reads Loam storage directly;
the only files opened are ones the reader names (controls and artifact).
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Any

from loam.models import Change, Question, Rubric, Run, Subject
from loam.reader import Reader, ReaderError

Json = dict[str, Any]

# An artifact larger than this is not offered as editable text: truncating it would
# make the exact patch editor lie, so it is withheld instead.
MAX_ARTIFACT_BYTES = 4 * 1024 * 1024


def evidence(project: Path) -> list[Json]:
    """Every change in `project`, newest first, with its evidence attached.

    Raises `ReaderError` when the project manifest cannot be opened.
    """
    reader = Reader(project)
    return [_change(reader, change) for change in reader.changes()]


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


def _change(reader: Reader, change: Change) -> Json:
    item: Json = change.model_dump(mode="json")
    runs = reader.runs(change.id)
    observations = reader.observations(change=change.id)
    run_items = [_run(reader, run) for run in runs]
    observation_items = [_observation(reader, o.model_dump(mode="json")) for o in observations]
    item["unfinished"] = change.unfinished
    item["artifact_present"] = reader.has_artifact(change.id)
    item["eligible"] = reader.eligible_basis(change.id)
    item["effective_controls"] = _controls(reader, change)
    item["runs"] = run_items
    item["observations"] = observation_items
    item["combined"] = _combined(reader, change, runs, observations)
    item["artifact_text"] = _artifact_text(reader, change)
    item["paths"] = _paths(reader, item)
    return item


def _controls(reader: Reader, change: Change) -> Json:
    if change.controls is None:
        return {}
    value = _read_json(reader, change.controls)
    return value if isinstance(value, dict) else {}


def _read_json(reader: Reader, path: str) -> Any:
    try:
        resolved = reader.resolve(path)
        return json.loads(Path(resolved.absolute).read_text(encoding="utf-8"))
    except (ReaderError, OSError, ValueError):
        return None


def _artifact_text(reader: Reader, change: Change) -> str | None:
    """Exact text of a single-file artifact, or None for a tree, binary, absent or huge file."""
    if change.artifact is None:
        return None
    try:
        file = Path(reader.resolve(change.artifact).absolute)
        if not file.is_file() or file.stat().st_size > MAX_ARTIFACT_BYTES:
            return None
        return file.read_bytes().decode("utf-8")  # bytes, so line endings survive exactly
    except (ReaderError, OSError, UnicodeDecodeError):
        return None


# ---- runs ------------------------------------------------------------------


def _run(reader: Reader, run: Run) -> Json:
    item: Json = run.model_dump(mode="json")
    files = reader.files(run.id)
    missing = set(files.missing)
    by_sample: dict[str, list[str]] = {}
    for output, dumped in zip(run.outputs, item["outputs"], strict=True):
        dumped["present"] = output.id not in missing
        by_sample.setdefault(output.sample, []).append(output.id)
    for sample in item["samples"]:
        sample["outputs"] = by_sample.get(sample["id"], [])
    item["unfinished"] = run.unfinished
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


def _observation(reader: Reader, item: Json) -> Json:
    """Add what the record alone leaves implicit: unfinished state and unanswered pairs."""
    answered = {
        (a["subject"]["kind"], a["subject"]["id"], a["question"]) for a in item["answers"]
    }
    item["unfinished"] = item["ended_at"] is None and item["outcome"] is None
    item["unanswered"] = [
        {"subject": subject, "question": question["id"]}
        for question in item["rubric"]["questions"]
        for subject in item["subjects"]
        if subject["kind"] == question["scope"]
        and (subject["kind"], subject["id"], question["id"]) not in answered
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


def _combined(reader: Reader, change: Change, runs: list[Run], observations: list[Any]) -> list[Json]:
    """Latest available answer per subject and question, never counting a retry twice.

    One entry per distinct question definition (matched by the reader, not by name) from the
    change's rubric and from every observation of its subjects. Unsuccessful and newer
    unavailable answers stay visible; an absent answer is never reported as zero or false.
    """
    rubrics: list[Rubric] = [change.rubric, *(o.rubric for o in observations)]
    owner: dict[str, str | None] = {}
    for o in observations:
        for answer in o.answers:
            owner[answer.id] = o.id
    scoped = _subjects(runs)

    entries: list[tuple[Question, list[Question]]] = []
    for rubric in rubrics:
        for question in rubric.questions:
            for known, same in entries:
                if reader.match(known, question):
                    same.append(question)
                    break
            else:
                entries.append((question, [question]))

    combined: list[Json] = []
    seen_summaries: list[tuple[Question, str]] = []
    for question, same in entries:
        subjects = scoped[question.scope]
        chosen = reader.latest(question, subjects)
        newer = reader.newer_unavailable(question, subjects)
        picked = {a.subject: a for a in chosen}
        later: dict[Subject, list[Any]] = {}
        for answer in newer:
            later.setdefault(answer.subject, []).append(answer)

        rows: list[Json] = []
        for subject in subjects:
            answer = picked.get(subject)
            unavailable = later.get(subject, [])
            rows.append(
                {
                    "subject": subject.model_dump(mode="json"),
                    "state": "value"
                    if answer is not None
                    else "unavailable"
                    if unavailable
                    else "unanswered",
                    "answer": _answer(answer, owner) if answer is not None else None,
                    "newer_unavailable": [_answer(a, owner) for a in unavailable],
                }
            )
        available = len(picked)
        combined.append(
            {
                "question": question.model_dump(mode="json"),
                "question_ids": list(dict.fromkeys(q.id for q in same)),
                "scope": question.scope,
                "subjects": rows,
                "coverage": {
                    "total": len(subjects),
                    "available": available,
                    "missing": len(subjects) - available,
                },
                "summaries": [],
            }
        )

    for rubric in rubrics:
        for summary in rubric.summaries:
            local = next((q for q in rubric.questions if q.id == summary.question), None)
            if local is None:
                continue
            slot = next(
                (i for i, (q, _) in enumerate(entries) if reader.match(q, local)), None
            )
            if slot is None:
                continue
            key = json.dumps(
                [summary.operation, summary.predicate.model_dump(mode="json") if summary.predicate else None],
                sort_keys=True,
            )
            if any(k == key for q, k in seen_summaries if reader.match(q, local)):
                continue
            seen_summaries.append((local, key))
            combined[slot]["summaries"].append(
                _summarize(reader, rubric, summary.id, scoped[local.scope], combined[slot])
            )
    return combined


def _answer(answer: Any, owner: dict[str, str | None]) -> Json:
    item: Json = answer.model_dump(mode="json")
    item["observation"] = owner.get(answer.id)
    return item


def _summarize(
    reader: Reader, rubric: Rubric, summary_id: str, subjects: list[Subject], entry: Json
) -> Json:
    chosen = [row["answer"]["id"] for row in entry["subjects"] if row["answer"] is not None]
    definition = next(s for s in rubric.summaries if s.id == summary_id)
    item: Json = {"definition": definition.model_dump(mode="json")}
    try:
        result = reader.summarize(rubric, summary_id, subjects, chosen)
        item["result"] = result.model_dump(mode="json")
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
