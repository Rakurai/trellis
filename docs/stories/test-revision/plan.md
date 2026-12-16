# Plan: revise the test suite to its protective core

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

As of 2026-12-15 · feature branch `feature/test-revision/main` at `26f06c9` · spec `plans/test-revision/spec.md` (retired at completion; recoverable from Git history, with the audit ledger under `plans/test-revision/audit/`).

## Outcome

The suite keeps only the protection the audit judged worth its cost, with every approved high-importance rule still asserted. The product did not change. The suite is now 256 Python cases, 47 web unit tests and two browser specs.

## Route

### Prune approval and proposal tests — Accepted

Issue #143, children #144 and #145, PR #146. Independent review found it supported.

### Prune qualification, execution and agent tests — Accepted

Issue #147, children #148, #149 and #150, PR #151. Review found two recovery-class survivor links the audit missed. The interrupted-attempt-frees-the-branch test and the gone-with-nothing-reported liveness test were restored.

### Prune shell and thread-reference tests, then clear shared support — Accepted

Issue #152, children #153, #154 and #155, PR #156. Review found no rework.

### Restore four invariants found unasserted — Accepted

Issue #157, child #158, PR #159. The whole-feature review found four rules asserted nowhere because deleted rows cited each other: engine launch failure, the exact set of mutating routes that can start a render, an unparsable run config as a visible 422, and the interrupted label in the web suite. All four came back verbatim from the base.

## Decisions

Slices were per area, not per ledger row. The audit's cross-area survivor check was fallible: three review passes each found links it missed. A future audit should check cited survivors against the whole suite, not area by area.

## Accepted losses beyond the story's list

The whole-feature review named these. None was restored.

- Approving when no version is saved returns 404 and starts nothing.
- The no-open-project guards on the proposal, view, thread and reference routes, and an unknown reference returning 404.
- The evaluation version shown in the UI. The server side stays asserted.
- A real-browser proposal save, version persistence and approve. Only the `create-project` and `references` browser specs remain.
- A recorded project that is gone at startup is asserted server-side only for an explicit startup path.
- The single-project guard is covered by the simultaneous-creation and cross-studio lock tests only.
- The engine-unavailable test asserts that the missing command's name stays out of the error message, not that every runner or path detail does.

## Left for the engineer

`IntegrationThread.subscribers` in `src/trellis_studio/thread.py` and `src/trellis_studio/examples/baseline/` are unused after the pruning. Neither was removed.
