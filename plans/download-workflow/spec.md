# Specification: Download an iteration's workflow

**Status.** Pending the lead's approval.

**Story.** `docs/stories/download-workflow/story.md`, from the lead's answers on 2026-12-28 and roadmap item `s-download`. It owns the behavior and acceptance criteria.

**Branch.** `feature/download-workflow/main`, worktree `.claude/worktrees/feature-download-workflow`, created by this workflow from `main` at `d489a5c`.

**Slice plan.** `plans/download-workflow/plan.md`. At completion it is retained in `docs/stories/download-workflow/`.

## Implementation requirements

- Serve the file through the existing guarded read behind `GET /api/project/items/{id}/file?path=<artifact>` (`src/trellis_studio/iteration_files.py`), which already admits an item's `artifact`. Check that the response can be a named attachment with the file's bytes unchanged. Settle the file-name pattern in slice design.
- `web/src/IterationCard.tsx` replaces nothing: it adds the control, the hint and the reason line beside the existing `Workflow: <path>` line.
- A directory named by `artifact` reports through the same reason line. No new failure kind is invented without returning it to the lead.

## Constraints

- The PRD owns behavior; the spike findings are evidence.
- `IterationCard.tsx` is shared with `s-project`'s reader fixes. Expect a small merge and tell that item's planner.
- The browser check is reviewer-only and needs a throwaway ComfyUI, or the engineer's authorization for the live one.

## Unresolved

Whether a directory `artifact` already fails in the guarded read with a usable kind. Slice design settles it from the code.
