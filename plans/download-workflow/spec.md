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

## Settled in slice design

- **Directory artifact.** The guarded read already refuses a directory `artifact` with 404 `output_not_found`, and an unreadable one with 500 `output_unreadable` (`docs/architecture.md`). No new kind and no route change. The route already serves the artifact as `application/json` with `Content-Disposition: attachment`, bytes unchanged.
- **Download mechanism.** The card's control fetches the file route, so a failure shows its reason beside the control instead of saving an error body as the workflow. On success it saves the response bytes as a file named by the pattern below.
- **File name.** `<branch>-<iteration id>.json`, from the `branch` and `id` of the card's own document. Every character outside letters, digits, `.`, `_` and `-` is removed from each part, and leading dots are removed from the name. Example: branch `feature/lighthouse`, iteration `i2` gives `featurelighthouse-i2.json`. Two branches that differ only in removed characters can share a name; the name is a hint, not an identity.
- **Reason wording.** `output_not_found` reads as the workflow file being missing or not a file; `output_unreadable` shows the route's message with the system's reason.
