"""Builders for qualification checks and evidence, for the pure-policy tests."""

from typing import Any

from trellis_studio.qualification import PresentSlot
from trellis_studio.run_config import Check


def check(
    id_: str,
    measure: str,
    threshold: dict[str, Any],
    *,
    kind: str = "required",
    scope: str = "per_output",
) -> Check:
    kind = "optional_target" if kind == "optional" else kind
    return Check.model_validate(
        {"id": id_, "label": id_, "kind": kind, "scope": scope, "measure": measure, "threshold": threshold}
    )


def at_least(value: float) -> dict[str, Any]:
    return {"kind": "score", "direction": "at_least", "value": value}


def at_most(value: float) -> dict[str, Any]:
    return {"kind": "score", "direction": "at_most", "value": value}


def scored(slot_id: str, **scores: float) -> PresentSlot:
    return PresentSlot(slot_id, scores=scores, detections=None)


def verdicts(result: Any) -> dict[tuple[str, str | None], str]:
    return {(v.check_id, v.slot_id): str(v.verdict) for v in result.verdicts}


def reasons(result: Any) -> list[tuple[str, str | None, str]]:
    return [(r.check_id, r.slot_id, str(r.cause)) for r in result.reasons]
