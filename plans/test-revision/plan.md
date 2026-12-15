# Plan: revise the test suite to its protective core

As of 2026-12-15 · feature branch `feature/test-revision/main` at `62ff88d` · spec `plans/test-revision/spec.md`.

## Outcome

The suite keeps only the protection the audit judged worth its cost, with every approved high-importance rule still asserted. The product does not change.

## Route

### Prune approval and proposal tests — Proposed next

Approval rows first, then proposal. The two areas share `INCOMPLETE_CASES` and the restored slot and render-count tests, so one reviewer sees both sides of every cited survivor. Covers the `approval` and `proposal` areas of the ledger, including `web/src/Approval.test.tsx`, `RunAgain.test.tsx`, `Position.test.tsx`, `Proposal.test.tsx` and `web/e2e/proposal.spec.ts`.

**Requires:** nothing outside this feature.

### Prune qualification, execution and agent tests — Tentative

Covers the `qualification`, `execution` and `agent` areas. Qualification and execution share `baseline_support.py` helpers with approval.

**Requires:** the approval and proposal slice merged, so shared helpers are pruned once against a settled base.

### Prune shell and thread-reference tests, then clear shared support — Tentative

Covers the `shell` and `thread-references` areas, including the web and e2e files, and then removes any helper in `tests/*_support.py`, `tests/conftest.py`, `web/src/fake*.ts` and `web/e2e/studio.ts` that no retained test uses.

**Requires:** the earlier two slices merged.

## Decisions

Slices are per area rather than one per ledger row because a row is too small to deliver an observable outcome, and a single slice is too large to review against the ledger. Settled: three slices. Reopen if the first slice's review shows the ledger's names or helper lists are unreliable.
