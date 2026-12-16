"""The fixed explanations of a run that did not produce a usable result.

The engine's own words (a failure's message, a manifest's prose) are never read. An explanation is chosen from the
failure's phase and code alone, so the vocabulary is closed and stable for persistence and the wire.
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
