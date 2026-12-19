"""The branch's goal: what its images are judged on, mirroring comfy-opt's `goal.yaml`.

The agent fills it as fields; Submit dumps it for `--file goal.yaml=`. The models also describe the goal to the
agent, so the schema it sees is the one that validates.
"""

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Axis(_Strict):
    name: str = Field(min_length=1, description="The score's name, as a short identifier.")
    description: str = Field(description="What a high score means, in words a judge can apply to one image.")
    weight: float = Field(gt=0, allow_inf_nan=False, description="This axis's share of the blend; above 0.")


class Element(_Strict):
    name: str = Field(min_length=1, description="Something that should or should not appear in the image.")
    description: str | None = Field(default=None, description="More detail, or null.")


class Goal(_Strict):
    axes: list[Axis] = Field(min_length=1, description="At least one scored axis.")
    required_elements: list[Element] = Field(default_factory=list, description="Must appear in every image.")
    optional_elements: list[Element] = Field(default_factory=list, description="Preferred, not required.")
    forbidden_elements: list[Element] = Field(default_factory=list, description="Must not appear.")

    @model_validator(mode="after")
    def _names_are_unique(self) -> "Goal":
        elements = [*self.required_elements, *self.optional_elements, *self.forbidden_elements]
        for kind, names in (("axis", [a.name for a in self.axes]), ("element", [e.name for e in elements])):
            repeated = sorted({name for name in names if names.count(name) > 1})
            if repeated:
                raise ValueError(f"each {kind} name must be unique, but {', '.join(repeated)} is listed twice")
        return self

    def yaml(self) -> str:
        document = {"task_type": "text_to_image", **self.model_dump(exclude_none=True)}
        return yaml.safe_dump(document, sort_keys=False)

    def words(self) -> list[str]:
        """The goal as sentences, the form the operator reads."""

        def plain(name: str) -> str:
            return name.replace("_", " ")

        def named(element: Element) -> str:
            detail = "" if element.description is None else f" ({element.description.rstrip('. ')})"
            return plain(element.name) + detail

        sentences = [
            f"Score {plain(axis.name)}: {axis.description.rstrip('. ')} (weight {axis.weight:g})." for axis in self.axes
        ]
        for label, elements in (
            ("Must show", self.required_elements),
            ("Should show", self.optional_elements),
            ("Must not show", self.forbidden_elements),
        ):
            sentences.extend(f"{label} {named(element)}." for element in elements)
        return sentences
