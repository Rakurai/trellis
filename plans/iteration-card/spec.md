# Specification: One card for each iteration

**Status.** Pending the lead's approval.

**Story.** `docs/stories/iteration-card/story.md`, written from the lead's answers in this planning session on 2026-12-28 and the roadmap item `s-card`. It owns the behavior and acceptance criteria.

**Branch.** `feature/iteration-card/main`, worktree `.claude/worktrees/feature-iteration-card`, created by this workflow from `main` at `7ac811d4088e95e18ada1241d675f8b4d94c7e4f`.

**Slice plan.** `plans/iteration-card/plan.md`. At completion it is retained in `docs/stories/iteration-card/`.

## Implementation requirements

- The new Iteration and Exploration documents replace the record shapes in `src/trellis_studio/records.py` and the evidence call in `src/trellis_studio/optimus.py`. The web card and group views move to the generated API types.
- The fake `clo` and the test documents come from the contract's types and the `iteration-more.json` fixture in Optimus's `docs/fixtures/caller`. Nothing runs against a real Optimus.
- The loopback file route serves only paths inside a run's `output_dir` or the iteration's `artifact`, resolved so `..` and symlinks cannot leave them (PRD P4).
- The agent's read tools in `src/trellis_studio/agent` move to the same reader.
- Delete the earlier shapes and the evidence path once nothing reads them.

## Constraints

- The PRD owns behavior. Where Optimus's published contract and the PRD differ, record the gap in `notes.md` and return it to the lead.
- Branch selection, the tree, paging, watching, requesting more runs and opening a workflow are other roadmap items.

## Unresolved

None blocks the slice. Open to slice design: whether the single slice is too large and splits into a card with its phases and failure, then samples, files, answers and extra runs.
