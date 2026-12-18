"""What the agent passes to its operations, validated at the operation boundary.

These models also describe the operations to the model, so the schema the agent sees is the one that validates.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from trellis_studio.run_config import Check

_MAX_ERRORS = 8
_MAX_LOCATION = 40


class _Arguments(BaseModel):
    """Unknown fields are refused, so a misspelt field is reported and not silently dropped."""

    model_config = ConfigDict(extra="forbid", strict=True)


class ReadArguments(_Arguments):
    version_id: str | None = Field(
        description="The version to read, as the identifier a draft or an earlier read returned. Null reads the newest."
    )


class ReadWorkflowTextArguments(_Arguments):
    version_id: str | None = Field(
        description="The version to read, as the identifier a draft or an earlier read returned. Null reads the newest."
    )
    offset: int | None = Field(
        ge=0,
        description="The character to start from: null for the start, else the next_offset an earlier page returned.",
    )


class ReadMainRevisionArguments(_Arguments):
    number: int = Field(description="The number of one Main revision, as list_main_revisions gives it.")


class ReadImageArguments(_Arguments):
    reference_id: str | None = Field(
        description="The identifier of one reference, as list_references gives it. Null when reading an attempt output."
    )
    attempt_id: str | None = Field(
        description="The identifier of one attempt, with slot_id, to read one of its retained output images."
    )
    slot_id: str | None = Field(description="The output slot of that attempt, as a result read lists it.")

    @model_validator(mode="after")
    def _names_one_image(self) -> "ReadImageArguments":
        """A reference alone, or an attempt with its slot, and nothing more."""
        by_reference = self.reference_id is not None and self.attempt_id is None and self.slot_id is None
        by_output = self.reference_id is None and self.attempt_id is not None and self.slot_id is not None
        if not (by_reference or by_output):
            raise ValueError("name either a reference_id alone, or an attempt_id together with its slot_id")
        return self


class ReadResultArguments(_Arguments):
    attempt_id: str = Field(description="The identifier of one attempt, as a result link or an earlier read gave it.")


class InstalledResourcesArguments(_Arguments):
    kind: Literal["node_types", "models"] | None = Field(
        description="Which list to read: node_types, models, or null for both."
    )


class DraftBinding(_Arguments):
    reference_id: str = Field(description="The identifier of a reference from list_references.")
    slot: str = Field(description="The name of one image input of the workflow, as the version's image_slots list it.")


class DraftArguments(_Arguments):
    based_on: str | None = Field(
        description="The identifier of the newest version, which this draft revises. Null only while no version exists."
    )
    workflow: object = Field(
        description="A ComfyUI workflow in UI format, as a JSON object or as JSON text. Null keeps the workflow of "
        "the version this draft revises, and is refused for a first draft."
    )
    bindings: list[DraftBinding] = Field(description="Which reference feeds which image input. Say all of them.")
    checks: list[Check] = Field(
        description="Every check of the proposal; a draft replaces the whole list. Each check's measure names a score "
        "axis the engine scores, or an element the engine looks for. A required or forbidden element is an explicit "
        "constraint the engine judges; an optional element is only a preference. At least one score axis is needed."
    )
    seeds: list[int] = Field(description="The seeds to render. Empty while they are not decided.")
    output_count: int | None = Field(description="How many outputs each render declares. Null while undecided.")


def describe_problems(error: ValidationError) -> str:
    """Field locations and rules in words. Never the offered values, which can be anything the model was given."""
    found: list[str] = []
    for problem in error.errors(include_input=False, include_url=False)[:_MAX_ERRORS]:
        location = ".".join(str(part)[:_MAX_LOCATION] for part in problem["loc"]) or "the arguments"
        found.append(f"{location}: {problem['msg']}")
    more = len(error.errors()) - _MAX_ERRORS
    suffix = f" ({more} more)" if more > 0 else ""
    return "The arguments are not valid. " + "; ".join(found) + suffix + ". Correct them and call again."
