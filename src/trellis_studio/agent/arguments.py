"""What the agent passes to its operations, validated at the operation boundary.

These models also describe the operations to the model, so the schema the agent sees is the one that validates.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trellis_studio.goal import Goal

_MAX_ERRORS = 8
_MAX_LOCATION = 40


class _Arguments(BaseModel):
    """Unknown fields are refused, so a misspelt field is reported and not silently dropped."""

    model_config = ConfigDict(extra="forbid", strict=True)


class ListCardsArguments(_Arguments):
    branch: str | None = Field(description="The branch to list. Null lists this conversation's branch.")


class ReadCardArguments(_Arguments):
    sha: str | None = Field(description="The card's sha, as list_cards gives it. Null reads this branch's open card.")


class ReadFileArguments(_Arguments):
    rev: str = Field(description="A branch name or a card's sha.")
    path: Literal["workflow.json", "goal.yaml", "clo/policy.yaml"] = Field(description="The file to read.")
    offset: int | None = Field(
        ge=0, description="The character to start from: null for the start, else the next_offset an earlier page gave."
    )


class ReadImageArguments(_Arguments):
    sha: str = Field(description="The card's sha.")
    n: int = Field(ge=0, description="Which output's image, counting from 0 in the order read_card lists the outputs.")


class ReadAttachmentArguments(_Arguments):
    id: str = Field(description="The attachment's id, as the operator's message names it.")
    offset: int | None = Field(ge=0, description="For text: the character to start from, else null for the start.")


class CardFile(_Arguments):
    attachment_id: str = Field(description="The attachment's id.")
    dest: str | None = Field(
        default=None,
        description="Experiment only: `workflow.json` for a ComfyUI export, or `input/<file name>` for an input image. "
        "A change's file has no dest: leave it null.",
    )
    input: str | None = Field(
        default=None,
        description="Change only: the name of the plugin input this file is for, or null while unassigned. An "
        "experiment's file has no input: leave it null.",
    )


class CardRow(_Arguments):
    question_id: str | None = Field(description="The question's id, or null for a new row; the studio gives it an id.")
    kind_id: str = Field(description="The row kind, as the rubric's question names it.")
    text: str = Field(description="The question, as the operator reads it.")
    value: int | float | str | None = Field(
        description="A number, one of the kind's allowed values, or null while it is not set."
    )
    every_image: bool = Field(
        default=False,
        description="For a yes/no kind: true when the answer must be true for every image. Otherwise false.",
    )


class WriteCardArguments(_Arguments):
    kind: Literal["change", "experiment"] = Field(
        description="`change` makes one change to the workflow. `experiment` explores toward the goal on its own."
    )
    change: str = Field(
        description="The instruction for the builder, in the operator's words, exact values verbatim. For an "
        "experiment, the idea in words, or an empty string to explore plainly."
    )
    context: str = Field(
        description="Change only: what the builder should know beyond the instruction, such as what a reference "
        "shows. Empty for none. For an experiment, empty."
    )
    sample_count: int | None = Field(
        ge=1, description="Change only: how many samples to render, or null while the operator has not set it."
    )
    goal: Goal | None = Field(
        description="Experiment only: what this branch should now pass; null keeps the current goal and is refused "
        "when there is none. A change has no goal: leave it null."
    )
    files: list[CardFile] = Field(description="Every attachment this card supplies. A write replaces the whole list.")
    rows: list[CardRow] | None = Field(
        description="Change only: the questions the operator scores the result by. Null seeds them from the branch's "
        "rubric the first time and keeps the draft's own afterwards; a list replaces them all. For an experiment, null."
    )


def describe_problems(error: ValidationError) -> str:
    """Field locations and rules in words. Never the offered values, which can be anything the model was given."""
    found: list[str] = []
    for problem in error.errors(include_input=False, include_url=False)[:_MAX_ERRORS]:
        location = ".".join(str(part)[:_MAX_LOCATION] for part in problem["loc"]) or "the arguments"
        found.append(f"{location}: {problem['msg']}")
    more = len(error.errors()) - _MAX_ERRORS
    suffix = f" ({more} more)" if more > 0 else ""
    return "The arguments are not valid. " + "; ".join(found) + suffix + ". Correct them and call again."
