# Specification: revise the test suite to its protective core

**Story:** `docs/stories/test-revision/story.md`, written from the engineer's request of 2026-12-15 and the roadmap entry `s-tests`. The story is the approved agreement. Archive destination for the plan at completion: `docs/stories/test-revision/`.

**Feature branch:** `feature/test-revision/main`, worktree `.claude/worktrees/feature-test-revision`, created by feature planning from `main` at `62ff88d`.

**Delivery:** the engineer asked for the feature to be taken through to completion and then opened as a PR, so the in-scope slice issues, slice merges into the feature branch and the feature PR are pre-authorized. Merging the feature PR into `main` stays with the engineer.

## Source of truth for what changes

The audit under `plans/test-revision/audit/` is the work list. It was produced on 2026-12-15 by reading the intent documents, `docs/TEST_STANDARDS.md`, every test and the product code each exercises, with a blind adversary per area and a cross-area survivor check. The suite was not run.

- `audit/ledger.md` is the header: scope, counts, the adversary tally, reconciliation and accepted losses.
- `audit/ledger-parts/<area>.md` holds each row's identifier, **final** disposition and adversary outcome. Where a fragment and a ledger part differ, the ledger part governs, because folding the adversary's contests and the four restorations changed some fragment dispositions.
- `audit/fragments/<area>.md` holds the reasoning per row and the **Support notes** listing helpers a deletion may leave dead.
- `audit/resolution-policy.md` is the written bar used to fold adversary verdicts.

Totals: 454 rows, keep 209, delete 237, consolidate 8, replace 0, clarify 0. A row may name several tests. Fourteen parametrized functions are split across two rows, because some of their cases are kept and some deleted: delete only the cases the ledger names.

## Requirements

- **R1.** Remove every test in a `delete` row. A cluster row names its members exactly.
- **R2.** For each `consolidate` row, fold the distinct case into the target the fragment names, and preserve the distinction the row records.
- **R3.** Leave every `keep` row's test as it is. The four restored tests stay.
- **R4.** Remove helpers, fixtures, constants and imports that only deleted tests used, using each fragment's Support notes as the starting list and confirming by search. `tests/test_run_config_view.py` imports the trimmed `INCOMPLETE_CASES` from `tests/test_baseline_approval.py`, so approval is pruned before proposal.
- **R5.** Change nothing in product code.
- **R6.** Report in the PR any product code the pruning leaves unused, without removing it.

## Constraints

- A deleted test is deleted where it sits. Retained tests are not tidied, renamed, moved or restructured.
- Consolidation touches only the named target.
- Test names in the ledger are the identifiers. A worker that cannot find one reports it rather than guessing.
- Validation follows `docs/agents/workflow.md`: a worker runs its touched tests, `ruff check` and `mypy` on touched Python and `typecheck` and `lint` for touched frontend files. The orchestrator runs the full mechanical set once on each slice tip. `npm run test:e2e` runs only in the independent reviewer.
- Deleting tests may drop coverage numbers. No coverage target applies.

## Slice shape

The work divides by behavioral area so each slice leaves a coherent, reviewable, green suite. See `plan.md`.
