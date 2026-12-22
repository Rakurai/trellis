# Slice plan: Editable change draft

Branch `feature/editable-change-draft/main`, base `fee5f13`.

| # | Slice | State |
|---|---|---|
| 1 | The draft stored with instruction, context, image count, files and rubric rows, rendered as an editable form with rows from `clo schema`, read-only during an agent reply, surviving restart. The old goal field is replaced. | merged (PR #373, issue #369) |
| 2 | The draft becomes a request document: rows and edits as `rubric_edits`, `clo validate` with errors on the named fields in Optimus's words, the effective image count shown and overridable, the "must be true for every image" flag, and the warning when removing a row takes its summary and objective. | merged (PR #377, issue #374) |
| 3 | Approve & Go: build the request from the visible form, validate, call `clo change`, card read-only afterwards, tested with the fake `clo`. Replaces the disabled Submit and its `approval_unavailable` refusal. | designed (issue #378) |


Slice 2 minor findings carried to slice 3: form-level errors show Optimus's correction without its path or code; a row whose kind changes away from boolean keeps its every-image summary until Optimus reports it; unchecking the every-image choice is not in the removal warning.

Slice 1 limitations carried forward from review: duplicate client `question_id`s are accepted until slice 2's validation; unsaved text can be lost if a reply starts before blur; `launch` keeps a dead non-experiment branch; `docs/architecture.md` lacks the `row-kinds` route.
