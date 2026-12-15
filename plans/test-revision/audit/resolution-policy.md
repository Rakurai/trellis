# Adversary resolution policy (one text for every fold)

Posture: young proof-of-concept, one local operator, no deployed users. Authority, idempotency, qualification semantics, recovery safety, repository integrity and the trust boundary are the high-importance invariant classes. Copy wording, layout, representation and incidental structure are low.

For each CONTESTED verdict:
1. **Margin failure.** Read every survivor the adversary named. If a named survivor is retained and asserts the invariant independently, the row becomes `consolidate` (distinct case folded into the survivor) or `delete`. If the survivor does not in fact assert it, the contest fails and the row stays, with the disagreement recorded.
2. **Invariant or oracle failure.** The row becomes `delete`. Where a narrower real invariant survives, it becomes `replace`, naming what the new assertion must establish independently.
3. **Unsettleable.** The row becomes `clarify`, with one narrow question.
4. **Invariant and margin granted, but the failure judged not worth owning** (cost exceeds protection):
   - KEEP over the objection for these high-importance classes: authority (nothing but an operator action submits a render, and the agent cannot invoke an authorized action), idempotent approval and retry, Run again eligibility, qualification verdicts (per-output vs aggregate, unverified vs failed), recovery (never signalling a process, interrupted vs running), repository integrity (a refused open or save changes nothing, and the working tree is untouched), the loopback refusal and the trust boundary (trusted value absent from tool results, thread, errors, logs).
   - FOLLOW the adversary (delete) for everything else: copy, layout, representation, error-message wording beyond "explained in words", and cosmetic or structural tests.
5. Record every contested-but-retained row's reason in the row's evidence column. Adversaries are blind to one another, so cross-area margins are rechecked in reconciliation.
