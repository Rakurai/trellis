"""Small, validated changes to one operator draft. The caller owns revision checks and persistence."""

import re
from pathlib import Path
from typing import Any, Literal

from loam.catalog import author_question, identify
from loam.models import ExecutionSpec, PathRef, Predicate, Question, Summary
from loam.reader import Reader
from loam.validation import validate_rubric
from pydantic import BaseModel, ConfigDict, Field, field_validator

Json = dict[str, Any]


class Decision(ValueError):
    """A choice only the operator can make. Raised for nothing else: a fixable argument or a protection is not one."""


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Instruction(Arguments):
    """Replace the draft source with an instruction for the builder. Use use_input to supply a file."""

    text: str = Field(min_length=1, pattern=r"\S")
    replace_source: Literal["edits"] | None = Field(
        default=None, description="Only if the operator explicitly chose to discard the pending exact edits."
    )
    summary: str | None = Field(default=None, pattern=r"\S", description="Short title for the complete instruction.")


class Patch(Arguments):
    op: Literal["add", "remove", "replace", "move", "copy", "test"]
    path: str = Field(pattern=r"^(?:/([^~]|~[01])*)?$")
    origin: str | None = Field(default=None, alias="from", pattern=r"^(?:/([^~]|~[01])*)?$")
    value: Any = None


class PassCondition(Predicate):
    model_config = ConfigDict(extra="forbid", strict=True)


class Edits(Arguments):
    """Append RFC 6902 operations to the current workflow. Send only new operations and summarize the full change.
    For a controlled seed use draft_seed instead of patching its graph value. A fresh seed once means
    a new fixed start. Use random only for ongoing variation."""

    ops: list[Patch] = Field(min_length=1)
    summary: str = Field(
        pattern=r"\S", description="One short title covering all pending edits, including earlier turns."
    )
    replace_source: Literal["instruction"] | None = Field(
        default=None, description="Only if the operator explicitly chose to discard the pending builder instruction."
    )


class WithdrawEdit(Arguments):
    """Withdraw one pending exact operation by zero-based index in the current draft's edits array."""

    index: int = Field(ge=0)
    summary: str | None = Field(
        default=None,
        pattern=r"\S",
        description="Short title covering all remaining edits. Omit for the last withdrawal.",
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


class Reduction(Arguments):
    operation: Literal["range", "median", "fraction", "count"]
    predicate: PassCondition | None = None


class SetQuestion(Arguments):
    """Omit id to create a question. Supply an existing id to revise it. Send only changed parameters.
    Use reference labels like a1 or c1/2. Omit summaries to keep compatible ones or pass [] to clear."""

    method: str
    output: str
    parameters: dict[str, str | int | float | bool | list[str] | None] = Field(default_factory=dict)
    summaries: list[Reduction] | None = None
    id: str | None = None


class RemoveQuestion(Arguments):
    """Remove one question and its dependent summaries by question ID."""

    id: str


class Reference(Arguments):
    """Reference another workflow by change ID. This neither supplies a picture nor changes the parent."""

    change: str


class UseInput(Arguments):
    """Assign a file on request. For a reviewed workflow use one of its declared input names. To replace a file
    an input already has, the operator must ask and replaces must be its current path from input_files.
    A render override stays as it is."""

    name: str = Field(pattern=r"\S")
    picture: str | None = Field(
        default=None,
        description="Selected picture p1, attachment a1 or project upload label from read_draft.",
    )
    from_input: str | None = Field(
        default=None,
        description="Instead of picture, assign an existing build input by name. Moves unused names, keeps bound ones.",
    )
    replaces: str | None = Field(
        default=None,
        description="Current build path of an occupied input, exactly as input_files shows it. Omit if empty.",
    )

    @field_validator("from_input", "replaces")
    @classmethod
    def nonblank(cls, value: str | None) -> str | None:
        # Validate optional names here so MCP forwards malformed assignments to Studio.
        if value is not None and not value.strip():
            raise ValueError("Omit this argument or supply a nonblank value")
        return value


def image_slots(draft: Json) -> set[str]:
    """Keep adapter binding names, including those inherited from the parent workflow."""
    review = draft.get("review") or {}
    controls = review.get("controls") or draft.get("controls") or {}
    bindings = set(controls.get("images", {}).values())
    bindings.update(slot["binding"] for slot in controls.get("slots", []))
    bindings.update(
        issue["field"].removeprefix("inputs.")
        for issue in review.get("unresolved", [])
        if issue["field"].startswith("inputs.")
    )
    return bindings


def missing_images(draft: Json) -> list[str]:
    assigned = {**((draft.get("review") or {}).get("inputs") or {}), **(draft.get("inputs") or {})}
    return sorted(
        name
        for name in image_slots(draft)
        if not (value := assigned.get(name)) or (isinstance(value, dict) and not str(value.get("path") or "").strip())
    )


def _paths(binding: object) -> list[str]:
    refs = binding if isinstance(binding, list) else [binding]
    return [str(ref["path"]) for ref in refs if isinstance(ref, dict) and str(ref.get("path") or "").strip()]


def _shown(paths: list[str]) -> str | list[str] | None:
    return paths[0] if len(paths) == 1 else paths or None


def build_inputs(draft: Json) -> Json:
    """The bindings a build would use: the reviewed capture's, then the draft's own."""
    return {**((draft.get("review") or {}).get("inputs") or {}), **(draft.get("inputs") or {})}


def effective_inputs(draft: Json) -> Json:
    """Per input, its build file, any render override and the file a render would use. Empty paths count as none."""
    build = build_inputs(draft)
    override = (draft.get("execution") or {}).get("inputs") or {}
    found: Json = {}
    for name in sorted(image_slots(draft) | build.keys() | override.keys()):
        chosen, replaced = _paths(build.get(name)), _paths(override.get(name))
        found[name] = {
            "build": _shown(chosen),
            "render_override": _shown(replaced),
            "effective": _shown(replaced or chosen),
        }
    return found


def _picture_ref(path: str) -> Json:
    return PathRef(location="external" if Path(path).is_absolute() else "project", path=path).model_dump()


TOOLS: dict[str, type[Arguments]] = {
    "draft_instruction": Instruction,
    "draft_edits": Edits,
    "withdraw_edit": WithdrawEdit,
    "draft_context": Context,
    "draft_samples": Samples,
    "draft_seed": Seed,
    "set_question": SetQuestion,
    "remove_question": RemoveQuestion,
    "add_reference": Reference,
    "use_input": UseInput,
}


def _new_id(rows: list[Json], prefix: str) -> str:
    used = {r["id"] for r in rows}
    return next(f"{prefix}{n}" for n in range(1, len(rows) + 2) if f"{prefix}{n}" not in used)


def _rubric(args: SetQuestion | RemoveQuestion, draft: Json, description: Json, images: dict[str, str]) -> Json:
    rubric = draft["rubric"]
    questions = list(rubric.get("questions", []))
    summaries = list(rubric.get("summaries", []))
    previous = next((q for q in questions if q["id"] == args.id), None)
    if args.id is not None and previous is None:
        ids = ", ".join(q["id"] for q in questions) or "none"
        create = " Omit id to create a question." if isinstance(args, SetQuestion) else ""
        raise ValueError(f"Fix: unknown question id. Existing IDs: {ids}.{create}")
    if isinstance(args, RemoveQuestion):
        questions = [q for q in questions if q["id"] != args.id]
        summaries = [s for s in summaries if s["question"] != args.id]
    else:
        methods = description.get("methods", [])
        parameters: Json = {}
        if previous is not None:
            mapped = identify(methods, Question.model_validate(previous))
            if mapped and mapped[0] == args.method:
                parameters.update(mapped[1])
        parameters.update(args.parameters)
        label = args.parameters.get("reference")
        if label is not None:
            if not isinstance(label, str) or label not in images:
                raise ValueError("Fix: reference must be an attached image label or a recorded output like c1/2.")
            parameters["reference"] = _picture_ref(images[label])
        identifier = args.id or _new_id(questions, "q")
        try:
            question = author_question(methods, args.method, parameters, args.output, identifier)
        except ValueError as exc:
            raise ValueError(f"Fix: {exc}") from exc
        new = question.model_dump(mode="json")
        if previous is None:
            questions.append(new)
        else:
            questions[questions.index(previous)] = new
        linked = [s for s in summaries if s["question"] == identifier]
        if args.summaries is None:
            for row in linked:
                objections: list[dict[str, str]] = []
                validate_rubric({"questions": [new], "summaries": [row]}, "rubric", objections)
                if objections:
                    summaries.remove(row)
        else:
            remaining = linked.copy()
            for reduction in args.summaries:
                predicate = reduction.predicate
                if reduction.operation == "fraction" and predicate is None and question.type == "boolean":
                    predicate = PassCondition(op="eq", value=True)
                summary = Summary(
                    id=_new_id(summaries, "s"), question=identifier, operation=reduction.operation, predicate=predicate
                )
                match = next((s for s in remaining if Reader.match_summary(Summary.model_validate(s), summary)), None)
                if match:
                    remaining.remove(match)
                else:
                    summaries.append(summary.model_dump(mode="json"))
            summaries = [s for s in summaries if s not in remaining]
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
    if isinstance(args, (Instruction, Edits, WithdrawEdit)):
        source = draft["source"]
        if draft.get("review") or source["kind"] not in ("instruction", "edits"):
            raise ValueError(
                "Fix: A reviewed capture cannot be replaced here, even with consent. "
                "For a missing file use use_input on this draft. Only the operator can start a separate draft."
            )
        prior = source.get("edits") or []
        if isinstance(args, Instruction):
            if prior and not args.replace_source:
                raise Decision(
                    "A builder request removes the pending exact edits even if it mentions them. "
                    "Keep them for approval first or replace them with the builder request?"
                )
            return {
                "source": {"kind": "instruction", "instruction": args.text},
                "summary": args.summary or args.text[:100],
            }
        if not draft.get("parent"):
            raise ValueError("Fix: No parent workflow. Use draft_instruction to start a workflow.")
        if isinstance(args, WithdrawEdit):
            if args.index >= len(prior):
                raise ValueError("Fix: Choose a pending operation by zero-based index from read_draft.")
            remaining = prior[: args.index] + prior[args.index + 1 :]
            if remaining and not args.summary:
                raise ValueError("Fix: Supply a summary covering all remaining edits.")
            return {"source": {"kind": "edits", "edits": remaining}, "summary": args.summary if remaining else None}
        if (source.get("instruction") or "").strip() and not args.replace_source:
            raise Decision(
                "Exact edits remove the pending builder instruction. "
                "Keep the instruction for approval first or replace it with exact edits?"
            )
        for i, op in enumerate(args.ops):
            if op.op in ("add", "replace", "test") and "value" not in op.model_fields_set:
                raise ValueError(f"Fix: ops.{i}.value is required for {op.op}.")
            if op.op in ("copy", "move") and op.origin is None:
                raise ValueError(f"Fix: ops.{i}.from is required for {op.op}.")
            if op.op != "test" and (
                _protected(draft, op.path)
                or (op.op == "move" and op.origin is not None and _protected(draft, op.origin))
            ):
                raise ValueError(
                    f"Fix: ops.{i} would change a frozen input. Edit another input, or ask the operator "
                    "to start a new branch."
                )
        additions = [op.model_dump(by_alias=True, exclude_unset=True) for op in args.ops]
        return {"source": {"kind": "edits", "edits": [*prior, *additions]}, "summary": args.summary}
    if isinstance(args, Context):
        return {"context": "\n".join(filter(None, [draft.get("context"), args.add]))}
    if isinstance(args, Samples):
        if draft["source"]["kind"] == "import":
            raise ValueError("Fix: An imported capture has no samples. Start an executable change from it first.")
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
                    raise ValueError("Fix: This seed is frozen. Change another seed, or ask for a new branch.")
                rows[i] = {**row, **args.model_dump(exclude_none=True)}
                changed: Json = {"controls": {**controls, "randomness": rows}}
                if handle := (draft.get("review") or {}).get("handle"):
                    changed["confirmed"] = {**(draft.get("confirmed") or {}), args.path: handle}
                return changed
        raise ValueError("Fix: path must match an existing seed path in the draft.")
    if isinstance(args, UseInput):
        if (args.picture is None) == (args.from_input is None):
            raise ValueError("Fix: supply either picture or from_input.")
        captured = draft.get("review")
        if captured and args.name not in image_slots(draft):
            raise ValueError(f"Fix: use one of this capture's media inputs: {sorted(image_slots(draft)) or 'none'}.")
        inputs = dict(draft["inputs"])
        if args.from_input is not None:
            ref = inputs.get(args.from_input)
            if not captured or not isinstance(ref, dict) or not str(ref.get("path", "")).strip():
                raise ValueError("Fix: choose a single existing build input on this capture.")
            if args.from_input not in image_slots(draft):
                del inputs[args.from_input]
        # Validate identity here so MCP returns an actionable refusal and Studio can record the failed binding.
        elif args.picture and re.fullmatch(r"[pa][1-9][0-9]*|u[a-zA-Z0-9]+", args.picture) and args.picture in images:
            ref = _picture_ref(images[args.picture])
        else:
            raise ValueError("Fix: use a current attachment, selected picture or read_draft upload label.")
        current = build_inputs(draft).get(args.name)
        held = _paths(current)
        if held and current != ref:
            if len(held) > 1 or isinstance(current, list):
                raise ValueError(f"Fix: {args.name} holds several files. The operator can replace them in Files.")
            if args.replaces is None:
                raise ValueError(
                    f"Fix: {args.name} already uses {held[0]}. Only if the operator asked to replace it, "
                    f"repeat use_input with replaces set to that path. Otherwise choose another input."
                )
            if args.replaces != held[0]:
                raise ValueError(f"Fix: {args.name} now uses {held[0]}, not {args.replaces}. Check input_files.")
        elif args.replaces is not None and args.replaces not in held:
            raise ValueError(f"Fix: {args.name} does not use {args.replaces}. Check input_files.")
        return {"inputs": {**inputs, args.name: ref}}
    if isinstance(args, Reference):
        if not any(c["id"] == args.change and c["eligible"] for c in state["changes"]):
            raise ValueError("Fix: choose an eligible recorded change from list_changes.")
        return {"references": list(dict.fromkeys([*draft["references"], args.change]))}
    if isinstance(args, (SetQuestion, RemoveQuestion)):
        return _rubric(args, draft, description, images)
    raise ValueError("Fix: unknown draft operation.")
