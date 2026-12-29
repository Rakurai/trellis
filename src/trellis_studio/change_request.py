"""The `change` request a draft stands for, built from the stored draft and Optimus's form for the branch.

The form's `inputs` say which file inputs take several paths. Nothing here runs `clo` or reads a file.
"""

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, Protocol


class DraftFile(Protocol):
    attachment: str
    input: str | None


class Draft(Protocol):
    change: str
    context: str
    sample_count: int
    questions: list[dict[str, Any]]
    summaries: list[dict[str, Any]]
    controls: dict[str, Any]
    reference: str | None
    inputs: dict[str, Any]
    kind: Literal["change", "explore", "integrate"]
    source: str | None
    conditions: list[dict[str, Any]]
    goal: str
    scope: str
    max_tries: int
    first_idea: str | None
    objective: dict[str, Any] | None

    @property
    def files(self) -> Sequence[DraftFile]: ...


class DraftProblems(Exception):
    """The draft cannot become a request; each problem names the request field and what to change."""

    def __init__(self, problems: list[tuple[str, str]]) -> None:
        super().__init__(" ".join(message for _, message in problems))
        self.problems = problems


def build_request(branch: str, draft: Draft, form: Mapping[str, Any], path_of: Callable[[str], Path]) -> dict[str, Any]:
    """Build a change, exploration or integration request. Files replace path defaults with the same name.
    A declaration with `multiple` takes a list, any other a single path."""
    declared = {item["name"]: bool(item.get("multiple")) for item in form.get("inputs", [])}
    assigned: dict[str, list[str]] = {}
    problems: list[tuple[str, str]] = []
    for file in draft.files:
        if file.input is None:
            continue
        elif file.input not in declared:
            problems.append((f"inputs.{file.input}", f"The plugin declares no input {file.input}."))
        else:
            assigned.setdefault(file.input, []).append(str(path_of(file.attachment)))
    for name, paths in assigned.items():
        if not declared[name] and len(paths) > 1:
            problems.append((f"inputs.{name}", f"The input {name} takes one file; {len(paths)} are assigned."))
    if problems:
        raise DraftProblems(problems)
    inputs = {**draft.inputs, **{name: paths if declared[name] else paths[0] for name, paths in assigned.items()}}
    request: dict[str, Any] = {
        "branch": branch,
        "context": draft.context,
        "questions": draft.questions,
        "summaries": draft.summaries,
        "sample_count": draft.sample_count,
        "inputs": inputs,
        "controls": draft.controls,
    }
    if draft.kind != "change":
        request.update(goal=draft.goal, scope=draft.scope, max_tries=draft.max_tries, conditions=draft.conditions)
        if draft.kind == "integrate":
            request["source"] = draft.source
        if draft.first_idea is not None:
            request["first_idea"] = draft.first_idea
        if draft.objective is not None:
            request["objective"] = draft.objective
    else:
        request["instruction"] = draft.change
    if draft.reference is not None:
        request["reference"] = draft.reference
    return request
