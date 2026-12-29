"""What the agent passes to its operations, validated at the operation boundary.

These models also describe the operations to the model, so the schema the agent sees is the one that validates.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_MAX_ERRORS = 8
_MAX_LOCATION = 40


class _Arguments(BaseModel):
    """Unknown fields are refused, so a misspelt field is reported and not silently dropped."""

    model_config = ConfigDict(extra="forbid", strict=True)


class ListCardsArguments(_Arguments):
    page: int = Field(default=1, ge=1, description="History page, starting at 1. Follow next_page for older work.")
    branch: str | None = Field(description="The branch to list. Null lists this conversation's branch.")


class ReadCardArguments(_Arguments):
    id: str | None = Field(description="The card's id, as list_cards gives it. Null reads this branch's open card.")


class ReadWorkflowArguments(_Arguments):
    id: str | None = Field(
        description="The card's id, as list_cards gives it. Null reads this branch's current workflow."
    )
    offset: int | None = Field(
        ge=0, description="The character to start from: null for the start, else the next_offset an earlier page gave."
    )


class ReadImageArguments(_Arguments):
    id: str = Field(description="The iteration's id.")
    n: int = Field(
        ge=0, description="Which file, counting from 0 across the iteration's runs and their samples in document order."
    )


class ReadAttachmentArguments(_Arguments):
    id: str = Field(description="The attachment's id, as the operator's message names it.")
    offset: int | None = Field(ge=0, description="For text: the character to start from, else null for the start.")


class CardFile(_Arguments):
    attachment_id: str = Field(description="The attachment's id.")
    input: str | None = Field(
        default=None,
        description="The name of the plugin input this file is for, or null while unassigned.",
    )


class ReadFormArguments(_Arguments):
    action: Literal["change", "explore", "integrate"] = Field(
        description="Which form: the change form, the explore form with its goal, scope and try budget, or the "
        "integrate form that brings a source iteration's finding into this branch."
    )
    source: str | None = Field(
        default=None, description="For integrate: the id of the source iteration. Null for the other forms."
    )


class WriteCardArguments(_Arguments):
    kind: Literal["change", "explore", "integrate"] = Field(
        description="A change, an exploration of a goal, or an integration of a source iteration's finding."
    )
    source: str | None = Field(
        default=None,
        description="For an integration: the id of the iteration that supplies the finding. Not a reference.",
    )
    conditions: list[dict[str, Any]] | None = Field(
        default=None,
        description="For an exploration or integration: the targets, each a mechanical or interpretive condition as "
        "the form shapes it. An empty list means no target; null keeps the draft's.",
    )
    change: str = Field(
        default="",
        description="For a change: instruction for the builder in the operator's own words. Empty for an exploration.",
    )
    goal: str | None = Field(default=None, description="For an exploration: what to achieve.")
    scope: str | None = Field(default=None, description="For an exploration: what the search may change.")
    max_tries: int | None = Field(default=None, ge=1, description="For an exploration: the finite try budget.")
    first_idea: str | None = Field(default=None, description="For an exploration: an optional first idea to try.")
    objective: dict[str, Any] | None = Field(
        default=None, description="For an exploration: the objective as the explore form shapes it."
    )
    context: str = ""
    sample_count: int | None = Field(default=None, ge=1)
    files: list[CardFile] = Field(default_factory=list)
    questions: list[dict[str, Any]] | None = None
    summaries: list[dict[str, Any]] | None = None
    reference: str | None = None
    controls: dict[str, Any] | None = None


def describe_problems(error: ValidationError) -> str:
    """Field locations and rules in words. Never the offered values, which can be anything the model was given."""
    found: list[str] = []
    for problem in error.errors(include_input=False, include_url=False)[:_MAX_ERRORS]:
        location = ".".join(str(part)[:_MAX_LOCATION] for part in problem["loc"]) or "the arguments"
        found.append(f"{location}: {problem['msg']}")
    more = len(error.errors()) - _MAX_ERRORS
    suffix = f" ({more} more)" if more > 0 else ""
    return "The arguments are not valid. " + "; ".join(found) + suffix + ". Correct them and call again."
