# Specification: One card for each iteration

**Status.** Approved. The corrective slice below was approved by the lead on 2026-12-28 after the review of PR #410.

**Story.** `docs/stories/iteration-card/story.md`, written from the lead's answers in this planning session on 2026-12-28 and the roadmap item `s-card`. It owns the behavior and acceptance criteria.

**Branch.** `feature/iteration-card/main`, worktree `.claude/worktrees/feature-iteration-card`, created by this workflow from `main` at `7ac811d4088e95e18ada1241d675f8b4d94c7e4f`.

**Slice plan.** `plans/iteration-card/plan.md`. At completion it is retained in `docs/stories/iteration-card/`.

## Implementation requirements

- The new Iteration and Exploration documents replace the record shapes in `src/trellis_studio/records.py` and the evidence call in `src/trellis_studio/optimus.py`. The web card and group views move to the generated API types.
- The fake `clo` and the test documents come from the contract's types and the `iteration-more.json` fixture in Optimus's `docs/fixtures/caller`. Nothing runs against a real Optimus.
- The loopback file route serves only paths inside a run's `output_dir` or the iteration's `artifact`, resolved so `..` and symlinks cannot leave them (PRD P4).
- The agent's read tools in `src/trellis_studio/agent` move to the same reader.
- Delete the earlier shapes and the evidence path once nothing reads them.
- A card carries no commit, so the card menu's branch and integrate actions leave it. Creating a branch from a commit and Approve keep working without the earlier shapes; `plans/iteration-card/notes.md` records how, and `s-project` rebuilds them on Optimus's own branch actions.

## Corrective slice

The review of PR #410 found the first delivery lost detail the PRD requires and designed some of that loss into task assignments. The story's corrective criteria 10 to 17 govern the second slice. Requirements for it:

- The PRD and the story own behavior. A slice design states outcomes and verifiable tests. It does not choose display strings, states or fallbacks the PRD and story do not state; where one is unstated, the design asks the feature planner.
- Before it publishes tasks, the design checks every behavior it prescribes against the PRD sections the criteria cite and against the card at `7ac811d`, and lists each operator capability the replacement removes.
- A test or assignment that contradicts the PRD or the story is a dispute, even when the code can satisfy it.
- Review is against the PRD, the story, this spec and the previous behavior, and looks for lost information, invented states and unapproved behavior change.

## Constraints

- The PRD owns behavior. Where Optimus's published contract and the PRD differ, record the gap in `notes.md` and return it to the lead.
- Branch selection, the tree, paging, watching, requesting more runs and opening a workflow are other roadmap items.

## Unresolved

None blocks the slice. Slice design kept the slice whole: the card, the file route and the agent tools share one reader and one file guard.
