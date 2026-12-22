# Specification: Editable change draft

**Story.** `docs/stories/editable-change-draft/story.md` (repository Markdown, approved by the engineer 2026-12-22 with the submit scope below). Roadmap item "Editable change draft"; PRD D1, D2, D3, A4, D6.

**Branch.** `feature/editable-change-draft/main`, base `main` at `fee5f13`. Worktree `.claude/worktrees/feature-editable-change-draft`, created by this workflow.

**Slice plan.** `plans/editable-change-draft/plan.md`; at completion it moves to `docs/stories/editable-change-draft/` and `plans/editable-change-draft/` is deleted.

## Agreed behavior

The story owns behavior and acceptance. Implementation decisions agreed with the engineer:

1. **Approve & Go calls `clo change`, narrowly.** It builds the request document from the visible form, has `clo validate` check it, and calls `clo change`, tested against the contract fixtures with the existing fake `clo`. Since PR 367 `main` reads cards only in the contract format, so the old lock-file submit path is not kept. The live card, progress events and run following remain in "Change and live card"; until then a submitted change's result appears as a card once Optimus's commit lands and history is read.
2. **The goal model is replaced.** A change draft has an instruction and rubric rows and no goal. The existing open card's change and goal fields give way to the new draft in this feature.
3. **Storage.** The draft stays in the thread's `card.json`, outside Git, extended for the new fields.
4. **Schema and validation.** The form reads rubric row kinds from `clo schema` and validates through `clo validate`, at the same call sites the real Optimus will use, fed from the fixtures in tests. Trellis holds no copy of any domain model.

## Constraints

- Rows, value controls and error paths come from Optimus's documents; error text is Optimus's own.
- The agent writes the draft only during its reply; the form is read-only then. No revision numbers.
- Only the operator's action submits (PRD D6).
- Validation follows the primer: `make check-fast` and named tests only. No sibling repository is changed. Nothing runs against a real Optimus.

## Out of scope

As in the story.
