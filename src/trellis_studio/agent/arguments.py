"""What the agent passes to its operations, validated at the operation boundary.

These models also describe the operations to the model, so the schema the agent sees is the one that validates.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_MAX_ERRORS = 8
_MAX_LOCATION = 40


class _Arguments(BaseModel):
    """Unknown fields are refused, so a misspelt field is reported and not silently dropped."""

    model_config = ConfigDict(extra="forbid", strict=True)


class ListTabsArguments(_Arguments):
    pass


class ListChangesArguments(_Arguments):
    page: int = Field(default=1, ge=1, description="History page, starting at 1. Follow next_page for older work.")


class ReadChangeArguments(_Arguments):
    id: str = Field(description="The change's id, as list_changes gives it.")
    offset: int | None = Field(
        default=None, ge=0, description="The character to start from: null for the start, else a next_offset."
    )


class ReadArtifactArguments(_Arguments):
    id: str = Field(description="The change's id, as list_changes gives it.")
    offset: int | None = Field(
        default=None, ge=0, description="The character to start from: null for the start, else a next_offset."
    )


class ReadAttachmentArguments(_Arguments):
    path: str = Field(description="The absolute path of an attachment, input or reported output file, as given.")
    offset: int | None = Field(default=None, ge=0, description="For text: the character to start from, or null.")


class ReadDraftArguments(_Arguments):
    pass


class WriteDraftArguments(_Arguments):
    draft: dict[str, Any] = Field(
        description="The draft fields to replace, each whole: source, parent, references, context, inputs, controls, "
        "rubric, summary, execution or limits. Omitted fields keep their values."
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
