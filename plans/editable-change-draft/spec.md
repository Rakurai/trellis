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

## Slice 1 design decisions

- **Change draft only.** The form and its fields apply to a card of kind `change`. An `experiment` card keeps its idea, goal and old run path untouched until the exploration draft feature; nothing in this feature extends it. A change draft carries no goal and `write_card` refuses one for a change.
- **Stored fields.** `card.json` of a change draft holds `change` (the instruction), `context`, `sample_count` (null until the operator sets it), `files` and `rows`. A row is `question_id`, `kind_id`, `text` and `value` (a number, one of the kind's allowed values, or null). A row added in the form has a null `question_id` and the studio assigns one on save. The kind's labels, bounds, units and allowed values are read from `clo schema row-kinds` and not stored.
- **Rows.** The draft's rows are the questions of the branch tip's rubric that carry a `kind_id`, read with `clo show <branch> --view rubric`, seeded once when the draft is first written with rows null. A question with no `kind_id` is not a form row and is left alone. A later write with rows null keeps the stored rows.
- **Read-only.** The card view carries `replying`, true exactly while a reply runs on the branch's thread. `PUT /api/project/branches/{branch}/card` replaces the whole form and is refused with 409 `reply_running` during a reply.
- **Submit meanwhile.** A change draft cannot be submitted until Approve & Go exists: `POST .../card/submit` is refused with 409 `approval_unavailable` and starts nothing, and the control stays disabled with "Approve & Go is not available yet." The old goal-file run path is not kept for a change.

## Constraints

- Rows, value controls and error paths come from Optimus's documents; error text is Optimus's own.
- The agent writes the draft only during its reply; the form is read-only then. No revision numbers.
- Only the operator's action submits (PRD D6).
- Validation follows the primer: `make check-fast` and named tests only. No sibling repository is changed. Nothing runs against a real Optimus.

## Out of scope

As in the story.
