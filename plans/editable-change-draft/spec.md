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

## Slice 2 design decisions

The request document follows `docs/caller-contract.md` and `docs/fixtures/caller/request-change.json` in Optimus; tests replay those fixtures through the fake `clo`.

- **One builder.** `src/trellis_studio/change_request.py` builds the `clo change` request from the stored draft, the row kinds (`clo schema row-kinds`) and the branch rubric at its tip (`clo show <branch> --view rubric`). Validation calls it now and Approve & Go calls the same function, so what is validated is what is sent.
- **Request keys.** `branch`, `instruction` (the draft's change), `context` (omitted when empty), `sample_count` (omitted until the operator overrides, so Optimus applies its own default), `rubric_edits` (omitted when the form changes no row) and `inputs` (see the open decision below). `reference_commit` and `execution_controls` are not form fields and are never sent.
- **Rows are the kind-made questions.** A question of the rubric without a `kind_id` is not a row and no edit touches it. A row's question is made from its kind as the contract's "Question made from a row kind" says: the row's `question_id` and `text`, the kind's `kind_id`, `answer_type`, `source`, `subject_scope`, and `measurement`, `units`, `bounds` and `allowed_values` where the kind declares them. Kind `parameters` are not stored; their values would appear in the text.
- **Edits, compared with the rubric at its tip.** A row whose `question_id` is not in the rubric is an `add` of its question. A row whose `kind_id` or `text` differs from the rubric's question of that id is a `replace` of the question (a changed value is not a difference, see below). A rubric question that has a `kind_id` and no row is removed. Entries are ordered so each applies against the rubric the previous left: summary removals, question removals, question replaces, question adds, summary adds, each group in rubric order, then row order.
- **Removing a row.** The edits remove every summary of the rubric that names the question (a `remove` of the summary, before the `remove` of the question, as the contract requires), then the question. A change request has no `direction` or `target_conditions` (they belong to `optimize`), so the objective that PRD D2 names is not part of a change draft. The verdict lists each removed row with the summaries that go with it, and the form says so before the operator submits.
- **The boolean flag.** A row of a boolean kind has `every_image`, stored with the row, "must be true for every image". It reads true when the rubric holds a summary over that question with `operation` `fraction`, `grouping` `all`, `subject_scope` `output` and `predicate` `eq` `true`; seeding a draft reads it, and the agent or the operator may set it. In the request, a true flag without such a summary adds the summary `s-<question id without "q-">-every-image` with exactly that declaration (the shape of `s-lighthouse-fraction` in `rubric.json`), and a false flag with such a summary removes it. The mechanical condition on the summary that PRD D2 names is a `target_conditions` entry of `optimize`; this slice adds none, and the stored flag is what the exploration draft will turn into one. A flag on a row of any other kind is ignored.
- **Validation.** `POST /api/project/branches/{branch}/card/validate` builds the request from the stored draft and runs `clo validate change --request -`. It answers `valid`, `errors`, `sample_count` (Optimus's `effective.sample_count`) and `removed` (`question_id`, `text`, `summaries` of each removed row). Each error is Optimus's `path`, `code` and `correction` plus the form field the studio resolves from the path: `instruction` is `change`, `context`, `sample_count`, a path under `inputs` is `files`, `rubric_edits[i]...` is `row` with the `question_id` of the row that edit came from, anything else is null (shown on the form). An edit that removed a row has no row on the form, so its error is null. Validation reads the draft and changes nothing; it is allowed during a reply and refused when the branch has no change draft. A refusal from `clo validate` reaches the caller in Optimus's words.
- **Image count.** The form shows `Optimus will use <n> images` from the verdict, n being the override when one is set and Optimus's default otherwise. The field's value is the override and null means no override.
- **Duplicate question ids.** A form or an agent write whose rows repeat a `question_id` is refused with `draft_invalid` (422), naming the id; the stored draft is unchanged.
- **Web.** Validation re-runs after each save and never blocks editing; a validation that fails is shown in its words and the form stays editable. The form's problems are one alert named "Validation" for errors that name no field in the form, the removal warning is a status named "Removed rows", and a boolean row has a checkbox "Must be true for every image". A field the operator edited and the form has not saved keeps its text when the studio's draft changes, other fields show the studio's, and the kept text is saved when the form is editable again.

### Open decisions (returned to the feature planner)

1. **A row's `value`.** The contract gives a question no place for a chosen value: its `bounds` and `allowed_values` are the kind's, and a change request has no conditions to carry one. The value is stored and shown as slice 1 left it and is not part of the request until the decision is made. Do not invent a mapping.
2. **Supplied files as `inputs`.** The contract maps a declared input name to caller paths and the caller never states a destination; a draft's `files` hold `workflow.json` or `input/<name>` destinations from the old path. Which input name a file goes under needs the plugin's declared inputs (`clo schema plugin`), which no fixture shows. This slice sends `inputs` for no file, and Approve & Go (slice 3) needs the decision first.

## Constraints

- Rows, value controls and error paths come from Optimus's documents; error text is Optimus's own.
- The agent writes the draft only during its reply; the form is read-only then. No revision numbers.
- Only the operator's action submits (PRD D6).
- Validation follows the primer: `make check-fast` and named tests only. No sibling repository is changed. Nothing runs against a real Optimus.

## Out of scope

As in the story.
