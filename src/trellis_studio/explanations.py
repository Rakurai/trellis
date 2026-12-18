"""The fixed explanations of a run that did not produce a usable result.

An explanation is chosen from the failure's phase and code, so the vocabulary is closed and stable for persistence and
the wire. The engine's stored words (a failure's message, a manifest's prose) are recorded as error details beside it.
"""

from enum import StrEnum


class Explanation(StrEnum):
    COMFYUI_UNREACHABLE = "comfyui_unreachable"
    WORKFLOW_REJECTED = "workflow_rejected"
    RENDER_FAILED = "render_failed"
    RENDER_TIMED_OUT = "render_timed_out"
    OUTPUT_UNREADABLE = "output_unreadable"
    COMFYUI_EXCHANGE_FAILED = "comfyui_exchange_failed"
    ENGINE_SETUP_FAILED = "engine_setup_failed"
    SCORING_FAILED = "scoring_failed"
    RESULT_UNRECOGNIZED = "result_unrecognized"


_TEXT = {
    Explanation.COMFYUI_UNREACHABLE: (
        "ComfyUI could not be reached, so nothing was rendered. Start ComfyUI and run again."
    ),
    Explanation.WORKFLOW_REJECTED: "ComfyUI rejected the workflow, so nothing was rendered. You can run again.",
    Explanation.RENDER_FAILED: "ComfyUI could not finish the render, so no output was produced. You can run again.",
    Explanation.RENDER_TIMED_OUT: (
        "The render took too long and was stopped, so no output was produced. You can run again."
    ),
    Explanation.OUTPUT_UNREADABLE: (
        "ComfyUI produced an output that could not be read, so none of it was used. You can run again."
    ),
    Explanation.COMFYUI_EXCHANGE_FAILED: (
        "Trellis could not complete its exchange with ComfyUI, so no output was produced. You can run again."
    ),
    Explanation.ENGINE_SETUP_FAILED: "comfy-opt could not set up the run, so nothing was rendered. You can run again.",
    Explanation.SCORING_FAILED: (
        "The render finished but comfy-opt could not score it, so no score was produced. You can run again."
    ),
    Explanation.RESULT_UNRECOGNIZED: (
        "comfy-opt reported a result Trellis does not recognize, so none of it was used. You can run again."
    ),
}


def explanation_text(explanation: Explanation) -> str:
    """The one fixed plain-words sentence for an explanation: what happened and that the operator can run again.

    It is product content, never built from anything the engine wrote.
    """
    return _TEXT[explanation]


_BY_PHASE = {
    "unreachable": Explanation.COMFYUI_UNREACHABLE,
    "submit": Explanation.WORKFLOW_REJECTED,
    "runtime": Explanation.RENDER_FAILED,
    "decode": Explanation.OUTPUT_UNREADABLE,
}


def explanation_for_failure(phase: str | None, code: str | None) -> Explanation:
    """The explanation a failure's phase and code choose; any phase this table does not know is unrecognized."""
    if phase is None:
        return Explanation.SCORING_FAILED if code == "evaluator_failed" else Explanation.ENGINE_SETUP_FAILED
    if phase == "mcp":
        return Explanation.RENDER_TIMED_OUT if code == "run_timeout" else Explanation.COMFYUI_EXCHANGE_FAILED
    return _BY_PHASE.get(phase, Explanation.RESULT_UNRECOGNIZED)
