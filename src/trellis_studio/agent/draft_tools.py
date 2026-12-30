"""Small, validated changes to one operator draft. The caller owns revision checks and persistence."""

from typing import Any, Literal

from loam.models import ExecutionSpec, PathRef, Predicate, Question, Submission
from loam.validation import validate_rubric
from pydantic import BaseModel, ConfigDict, Field

Json = dict[str, Any]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Instruction(Arguments):
    """Replace the draft source with an instruction for the builder. Attached photos become construction inputs."""

    text: str = Field(min_length=1, pattern=r"\S")


class Patch(Arguments):
    op: Literal["add", "remove", "replace", "move", "copy", "test"]
    path: str = Field(pattern=r"^(?:/([^~]|~[01])*)?$")
    origin: str | None = Field(default=None, alias="from", pattern=r"^(?:/([^~]|~[01])*)?$")
    value: Any = None


class PassCondition(Predicate):
    model_config = ConfigDict(extra="forbid", strict=True)


class Edits(Arguments):
    """Append RFC 6902 operations to the current workflow. Send only new operations and summarize the full change."""

    ops: list[Patch] = Field(min_length=1)
    summary: str = Field(
        pattern=r"\S", description="One short sentence saying what changes, for the change history."
    )


class Context(Arguments):
    """Append a note to existing construction context."""

    add: str = Field(min_length=1, pattern=r"\S")


class Samples(Arguments):
    """Set the number of samples to generate, preserving inputs and scoring."""

    count: int = Field(ge=1)


class Seed(Arguments):
    """Set one existing seed's policy by its exact workflow path. Omit start to preserve it."""

    path: str
    policy: str
    start: int | None = Field(default=None, ge=0, le=2**64 - 1)


class AddQuestion(Arguments):
    """Add a measurement by name or a judged output question by text and type. For ratings anchor min and max
    in text (1 = different, 5 = same pose). Use reference labels like a1 or c1/2. Nonboolean fractions need
    passes, e.g. {"op":"ge","value":4}."""

    text: str | None = Field(default=None, min_length=1)
    type: Literal["integer", "number", "boolean", "text"] | None = None
    measurement: str | None = None
    min: float | None = None
    max: float | None = None
    choices: list[str | bool | int | float] = Field(default_factory=list)
    reference: str | None = None
    summarize: Literal["range", "median", "fraction", "count"] | None = None
    passes: PassCondition | None = None


class RemoveQuestion(Arguments):
    """Remove one question and its dependent summaries by question ID."""

    id: str


class Reference(Arguments):
    """Add a recorded change ID to the construction references."""

    change: str


TOOLS: dict[str, type[Arguments]] = {
    "draft_instruction": Instruction,
    "draft_edits": Edits,
    "draft_context": Context,
    "draft_samples": Samples,
    "draft_seed": Seed,
    "add_question": AddQuestion,
    "remove_question": RemoveQuestion,
    "add_reference": Reference,
}


def _new_id(rows: list[Json], prefix: str) -> str:
    used = {r["id"] for r in rows}
    return next(f"{prefix}{n}" for n in range(1, len(rows) + 2) if f"{prefix}{n}" not in used)


def _rubric(args: AddQuestion | RemoveQuestion, draft: Json, description: Json, images: dict[str, str]) -> Json:
    rubric = draft["rubric"]
    questions = list(rubric.get("questions", []))
    summaries = list(rubric.get("summaries", []))
    if isinstance(args, RemoveQuestion):
        remaining = [q for q in questions if q["id"] != args.id]
        if len(remaining) == len(questions):
            raise ValueError("Fix: unknown question id. Read the draft.")
        questions = remaining
        summaries = [s for s in summaries if s["question"] != args.id]
    else:
        identifier = _new_id(questions, "q")
        if args.measurement is not None:
            entry = next((m for m in description.get("measurements", []) if m["measurement"] == args.measurement), None)
            if entry is None or args.reference is not None:
                raise ValueError("Fix: choose a listed measurement. Only judged questions take a reference.")
            question = Question.model_validate({**entry, "id": identifier})
        else:
            if not args.text or not args.text.strip() or not args.type:
                raise ValueError("Fix: judged questions require text and type.")
            parameters: Json = {}
            if args.reference is not None:
                if args.reference not in images:
                    raise ValueError("Ask: Which attached image or recorded output should be the reference?")
                parameters["reference"] = PathRef(location="project", path=images[args.reference]).model_dump()
            question = Question(
                id=identifier,
                text=args.text,
                type=args.type,
                scope="output",
                method="judge",
                min=args.min,
                max=args.max,
                choices=args.choices,
                parameters=parameters,
            )
        questions.append(question.model_dump(mode="json"))
        if args.passes is not None and args.summarize != "fraction":
            raise ValueError("Fix: passes only applies to a fraction.")
        if args.summarize:
            predicate = args.passes.model_dump() if args.passes is not None else None
            if args.summarize == "fraction" and predicate is None:
                if question.type != "boolean":
                    raise ValueError("Fix: supply passes for a nonboolean fraction.")
                predicate = {"op": "eq", "value": True}
            summaries.append(
                dict(id=_new_id(summaries, "s"), question=identifier, operation=args.summarize, predicate=predicate)
            )
    updated = {**rubric, "questions": questions, "summaries": summaries}
    errors: list[dict[str, str]] = []
    validate_rubric(updated, "rubric", errors)
    if errors:
        raise ValueError(f"Fix: {errors[0]['field']}: {errors[0]['message']}")
    return {"rubric": updated}


def _protected(draft: Json, path: str) -> bool:
    return any(
        path == p or path.startswith(p + "/") or p.startswith(path + "/") for p in draft["controls"].get("frozen", [])
    )


def edit(args: Arguments, draft: Json, state: Json, images: dict[str, str]) -> Json:
    description = state.get("description", {})
    if isinstance(args, (Instruction, Edits)):
        if draft.get("review") or draft["source"]["kind"] not in ("instruction", "edits"):
            raise ValueError("Ask: Start a separate draft instead of replacing the reviewed capture?")
        if isinstance(args, Instruction):
            submission = Submission(kind="instruction", source={"instruction": args.text})
        else:
            if not draft.get("parent"):
                raise ValueError("Ask: Which recorded workflow do you want to edit?")
            for i, op in enumerate(args.ops):
                if op.op in ("add", "replace", "test") and "value" not in op.model_fields_set:
                    raise ValueError(f"Fix: ops.{i}.value is required for {op.op}.")
                if op.op in ("copy", "move") and op.origin is None:
                    raise ValueError(f"Fix: ops.{i}.from is required for {op.op}.")
                if op.op != "test" and (
                    _protected(draft, op.path)
                    or (op.op == "move" and op.origin is not None and _protected(draft, op.origin))
                ):
                    raise ValueError(f"Ask: ops.{i} would change a frozen input. Choose another input?")
            prior = draft["source"].get("edits", [])
            additions = [op.model_dump(by_alias=True, exclude_unset=True) for op in args.ops]
            submission = Submission(kind="edits", source={"edits": [*prior, *additions]})
        patch: Json = {"source": {"kind": submission.kind, **submission.source}}
        if isinstance(args, Edits):
            patch["summary"] = args.summary
        return patch
    if isinstance(args, Context):
        return {"context": "\n".join(filter(None, [draft.get("context"), args.add]))}
    if isinstance(args, Samples):
        if draft["source"]["kind"] == "import":
            raise ValueError("Ask: Start an executable change after importing?")
        spec = ExecutionSpec(count=args.count)
        return {"execution": {**(draft.get("execution") or spec.model_dump()), "count": spec.count}}
    if isinstance(args, Seed):
        if args.policy not in description.get("policies", []):
            raise ValueError("Fix: policy must be one of the listed seed policies.")
        controls = draft["controls"]
        rows = list(controls.get("randomness", []))
        for i, row in enumerate(rows):
            if row["path"] == args.path:
                if _protected(draft, args.path) and (
                    args.policy != "fixed" or (args.start is not None and args.start != row.get("start"))
                ):
                    raise ValueError("Ask: This seed is frozen. Which other seed should change?")
                rows[i] = {**row, **args.model_dump(exclude_none=True)}
                changed: Json = {"controls": {**controls, "randomness": rows}}
                if handle := (draft.get("review") or {}).get("handle"):
                    changed["confirmed"] = {**(draft.get("confirmed") or {}), args.path: handle}
                return changed
        raise ValueError("Fix: path must match an existing seed path in the draft.")
    if isinstance(args, Reference):
        if not any(c["id"] == args.change and c["eligible"] for c in state["changes"]):
            raise ValueError("Fix: choose an eligible recorded change from list_changes.")
        return {"references": list(dict.fromkeys([*draft["references"], args.change]))}
    if isinstance(args, (AddQuestion, RemoveQuestion)):
        return _rubric(args, draft, description, images)
    raise ValueError("Fix: unknown draft operation.")
