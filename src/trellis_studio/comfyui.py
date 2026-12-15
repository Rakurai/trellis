"""The ComfyUI boundary: the only module that knows what a ComfyUI workflow means.

The production inspector arrives in a later task of the baseline-execution slice. Callers read an inspection through
these protocols, so any object with the same attributes (a production report or a test fake) is accepted.
"""

from typing import Protocol


class WorkflowProblem(Protocol):
    """A structural problem ComfyUI reports with a workflow; `kind` is ComfyUI's own open vocabulary."""

    @property
    def kind(self) -> str: ...

    @property
    def detail(self) -> str: ...


class WorkflowInspection(Protocol):
    @property
    def image_slots(self) -> frozenset[str]: ...

    @property
    def problems(self) -> tuple[WorkflowProblem, ...]: ...


class WorkflowInspector(Protocol):
    async def inspect(self, workflow: bytes) -> WorkflowInspection:
        """Report the image input slots the workflow needs and any structural problems."""
        ...
