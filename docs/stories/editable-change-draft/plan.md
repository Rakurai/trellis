# Slice plan: Editable change draft

Branch `feature/editable-change-draft/main`. All slices merged.

| # | Slice | State |
|---|---|---|
| 1 | The draft stored with instruction, context, image count, files and rubric rows, rendered as an editable form with rows from `clo schema row-kinds`, read-only during an agent reply, surviving restart. The old goal field is replaced. | merged (PR #373, issue #369) |
| 2 | The draft becomes a request document: rows and edits as `rubric_edits`, `clo validate` with errors on the named fields in Optimus's words, the effective image count shown and overridable, the "must be true for every image" flag, and the warning when removing a row takes its summaries. | merged (PR #377, issue #374) |
| 3 | Approve & Go: build the request from the visible form, validate, call `clo change`, card read-only while it runs, declared inputs for supplied files; the disabled Submit and `approval_unavailable` refusal are removed. | merged (PR #382, issue #378) |
| 4 | Corrective, from whole-feature review: Approve & Go settles the form before it submits and is refused during an agent reply. | merged (PR #385, issue #383) |

Issues: #369, #374, #378 and #383, with child tasks #370 to #372, #375, #376, #379 to #381 and #384. The decisions and the follow-ups not fixed are kept beside this plan in `notes.md`; the story and `docs/architecture.md` own the surviving behavior.
