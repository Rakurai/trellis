"""The `clo change` request a change draft stands for, built from the stored draft, the plugin's row kinds and the
branch's rubric at its tip.

Validation and Approve & Go both call `build_request`, so what is validated is what is sent. The mappings are
recorded in `docs/stories/editable-change-draft/notes.md` ("Slice 2 design decisions"). Nothing here runs `clo` or
reads a file.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from trellis_studio.errors import ErrorKind, StudioError

KIND_KEYS = ("answer_type", "source", "subject_scope", "measurement", "units", "bounds", "allowed_values")
"""What a row kind declares that its questions carry, besides the kind's own id."""

_EDIT_PATH = re.compile(r"^rubric_edits\[(\d+)\]")
_INPUT_PATH = re.compile(r"^inputs\.(.+)\[(\d+)\]$")

Field = Literal["change", "context", "sample_count", "files", "row"]


class DraftRow(Protocol):
    question_id: str
    kind_id: str
    text: str
    every_image: bool


class Draft(Protocol):
    change: str
    context: str
    sample_count: int | None

    @property
    def rows(self) -> Sequence[Any]: ...

    @property
    def files(self) -> Sequence[Any]: ...


class RemovedRow(BaseModel):
    """A row of the rubric the draft no longer has, with the summaries that go with it."""

    question_id: str
    text: str
    summaries: list[str]


@dataclass(frozen=True)
class BuiltRequest:
    request: dict[str, Any]
    origins: list[str | None]
    """For each entry of `rubric_edits`, the `question_id` of the row it came from; None for a removal."""
    removed: list[RemovedRow]
    every_image_removed: list[RemovedRow]
    """For each row still on the form whose every-image choice is off, the summaries the request removes."""
    assigned: dict[str, list[str]]
    """For each input name, the attachment ids of the files assigned to it, in draft order."""


def holds_every_image(summary: Mapping[str, Any]) -> bool:
    """Whether a summary declares "true for every image": the fraction of outputs answering true, over all."""
    predicate = summary.get("predicate") or {}
    return (
        summary.get("operation") == "fraction"
        and summary.get("grouping") == "all"
        and summary.get("subject_scope") == "output"
        and predicate.get("comparator") == "eq"
        and predicate.get("threshold") is True
    )


def every_image_summaries(rubric: Mapping[str, Any], question_id: str) -> list[Mapping[str, Any]]:
    """The summaries of the rubric that make `question_id` true for every image."""
    return [
        s for s in rubric.get("summaries", []) if s.get("question_id") == question_id and holds_every_image(s)
    ]


def _question_of(row: DraftRow, kinds: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """The question a row's kind makes: the row's id and text, the kind's id and what it declares."""
    kind = kinds.get(row.kind_id)
    if kind is None:
        raise StudioError(
            ErrorKind.DRAFT_INVALID,
            f"Row {row.question_id} has the kind {row.kind_id}, which the plugin does not declare.",
        )
    declared = {key: kind[key] for key in KIND_KEYS if key in kind}
    return {"question_id": row.question_id, "text": row.text, **declared, "kind_id": row.kind_id}


def _edit(op: str, target: str, identity: str, definition: dict[str, Any] | None = None) -> dict[str, Any]:
    edit: dict[str, Any] = {"op": op, "target": target, "id": identity}
    if definition is not None:
        edit["definition"] = definition
    return edit


def _every_image_summary(question_id: str) -> dict[str, Any]:
    return {
        "summary_id": f"s-{question_id.removeprefix('q-')}-every-image",
        "question_id": question_id,
        "subject_scope": "output",
        "grouping": "all",
        "operation": "fraction",
        "predicate": {"comparator": "eq", "threshold": True},
    }


def build_request(
    branch: str,
    draft: Draft,
    row_kinds: Mapping[str, Any],
    rubric: Mapping[str, Any],
    path_of: Callable[[str], Path],
) -> BuiltRequest:
    """The `clo change` request of `draft` against the rubric at the branch tip, in the order Optimus applies edits:
    summary removals, question removals, question replaces, question adds, summary adds."""
    kinds = {kind["kind_id"]: kind for kind in row_kinds.get("row_kinds", [])}
    rubric_questions = {q["question_id"]: q for q in rubric.get("questions", []) if q.get("kind_id")}
    rows = {row.question_id: row for row in draft.rows}
    summaries = rubric.get("summaries", [])

    removed_ids = [qid for qid in rubric_questions if qid not in rows]
    unchosen = {
        s["summary_id"]: row.question_id
        for s in summaries
        if (row := rows.get(s.get("question_id", ""))) is not None
        and holds_every_image(s)
        and not (row.every_image and _boolean(kinds, row))
    }
    dropped = {s["summary_id"] for s in summaries if s.get("question_id") in removed_ids} | set(unchosen)
    edits: list[dict[str, Any]] = []
    origins: list[str | None] = []

    def add(edit: dict[str, Any], origin: str | None) -> None:
        edits.append(edit)
        origins.append(origin)

    for summary in summaries:
        if summary["summary_id"] in dropped:
            add(_edit("remove", "summary", summary["summary_id"]), None)
    for question_id in removed_ids:
        add(_edit("remove", "question", question_id), None)
    for question_id, existing in rubric_questions.items():
        row = rows.get(question_id)
        if row is not None and (row.kind_id != existing["kind_id"] or row.text != existing["text"]):
            add(_edit("replace", "question", question_id, _question_of(row, kinds)), question_id)
    for row in draft.rows:
        if row.question_id not in rubric_questions:
            add(_edit("add", "question", row.question_id, _question_of(row, kinds)), row.question_id)
    for row in draft.rows:
        if row.every_image and _boolean(kinds, row) and not _has_every_image(rubric, row, rubric_questions):
            summary = _every_image_summary(row.question_id)
            add(_edit("add", "summary", summary["summary_id"], summary), row.question_id)

    request: dict[str, Any] = {"branch": branch, "instruction": draft.change}
    if draft.context:
        request["context"] = draft.context
    if draft.sample_count is not None:
        request["sample_count"] = draft.sample_count
    if edits:
        request["rubric_edits"] = edits
    assigned: dict[str, list[str]] = {}
    for file in draft.files:
        if file.input is not None:
            assigned.setdefault(file.input, []).append(file.attachment)
    if assigned:
        request["inputs"] = {name: [str(path_of(a)) for a in ids] for name, ids in assigned.items()}
    removed = [
        RemovedRow(
            question_id=question_id,
            text=rubric_questions[question_id]["text"],
            summaries=[s["summary_id"] for s in summaries if s.get("question_id") == question_id],
        )
        for question_id in removed_ids
    ]
    every_image_removed = [
        RemovedRow(
            question_id=question_id,
            text=rows[question_id].text,
            summaries=[summary_id for summary_id, owner in unchosen.items() if owner == question_id],
        )
        for question_id in dict.fromkeys(unchosen.values())
        if not rows[question_id].every_image
    ]
    return BuiltRequest(request, origins, removed, every_image_removed, assigned)


def _boolean(kinds: Mapping[str, Mapping[str, Any]], row: DraftRow) -> bool:
    kind = kinds.get(row.kind_id)
    return kind is not None and kind.get("answer_type") == "boolean"


def _has_every_image(rubric: Mapping[str, Any], row: DraftRow, rubric_questions: Mapping[str, Any]) -> bool:
    """Whether the rubric already holds the summary for a row. A row that replaces nothing in the rubric has none."""
    return row.question_id in rubric_questions and bool(every_image_summaries(rubric, row.question_id))


def field_of(
    path: str, origins: Sequence[str | None], assigned: Mapping[str, Sequence[str]]
) -> tuple[Field | None, str | None, str | None]:
    """The form field an Optimus error path resolves to and, for a row, the question id of that row; for
    `inputs.<name>[<i>]`, the attachment id of the i-th file assigned that name."""
    if path == "instruction":
        return "change", None, None
    if path in ("context", "sample_count"):
        return path, None, None  # type: ignore[return-value]  # the two literals above
    if (file := _INPUT_PATH.match(path)) is not None:
        ids = assigned.get(file.group(1), [])
        index = int(file.group(2))
        return "files", None, ids[index] if index < len(ids) else None
    if path == "inputs" or path.startswith("inputs."):
        return "files", None, None
    if (found := _EDIT_PATH.match(path)) is not None:
        index = int(found.group(1))
        origin = origins[index] if index < len(origins) else None
        return ("row", origin, None) if origin is not None else (None, None, None)
    return None, None, None
