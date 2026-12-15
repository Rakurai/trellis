"""An aggregate check never holds over a set with a slot that has no evidence (slice #96, R2).

`docs/model.md`: a result qualifies only when every slot the required checks cover is present, and an aggregate judges
the set of outputs together, so it covers every slot. When any slot is a `MissingSlot` the aggregate check is
unverified however well the engine's aggregate scores. A render or evaluation failure reaches `qualify` as a
`MissingSlot` too: it has no evidence for the slot. A per-output check on the other slots is judged as before.
"""

from test_qualification import at_least, at_most, check, reasons, scored, verdicts
from trellis_studio.qualification import MissingSlot, qualify


def test_an_aggregate_that_holds_does_not_stand_in_for_a_slot_with_no_evidence() -> None:
    checks = [check("cap", "n", at_most(0.5), scope="aggregate")]

    result = qualify(checks, [scored("output-1", n=0.1), MissingSlot("output-2")], {"n": 0.1})

    assert verdicts(result) == {("cap", None): "unverified"}
    assert result.qualifies is False
    assert reasons(result) == [("cap", None, "missing_evidence")]


def test_a_missing_slot_makes_an_optional_aggregate_unverified_without_a_reason_and_leaves_other_checks_alone() -> None:
    checks = [
        check("floor", "m", at_least(0.5)),
        check("stretch", "n", at_most(0.5), kind="optional", scope="aggregate"),
    ]

    result = qualify(checks, [scored("output-1", m=0.9), MissingSlot("output-2")], {"n": 0.1})

    assert verdicts(result) == {
        ("floor", "output-1"): "passed",
        ("floor", "output-2"): "unverified",
        ("stretch", None): "unverified",
    }
    assert reasons(result) == [("floor", "output-2", "missing_evidence")]
