# Slice plan: Editable change draft

Branch `feature/editable-change-draft/main`. All slices merged.

| # | Slice | State |
|---|---|---|
| 1 | The draft stored with instruction, context, image count, files and rubric rows, rendered as an editable form with rows from `clo schema row-kinds`, read-only during an agent reply, surviving restart. The old goal field is replaced. | merged (PR #373, issue #369) |
| 2 | The draft becomes a request document: rows and edits as `rubric_edits`, `clo validate` with errors on the named fields in Optimus's words, the effective image count shown and overridable, the "must be true for every image" flag, and the warning when removing a row takes its summaries. | merged (PR #377, issue #374) |
| 3 | Approve & Go: build the request from the visible form, validate, call `clo change`, card read-only while it runs, declared inputs for supplied files; the disabled Submit and `approval_unavailable` refusal are removed. | merged (PR #382, issue #378) |
| 4 | Corrective, from whole-feature review: Approve & Go settles the form before it submits and is refused during an agent reply. | merged (PR #385, issue #383) |
| 5 | Corrective, from the lead's direction review of PR #386: no Value control on a change draft, no `value` in the rows the agent reads or writes, and a test that fails if a visible control's value is absent from the request. | merged (PR #389, issue #387) |

Issues: #369, #374, #378, #383 and #387, with child tasks #370 to #372, #375, #376, #379 to #381, #384 and #388. The decisions and the follow-ups not fixed are kept beside this plan in `notes.md`; the story and `docs/architecture.md` own the surviving behavior.
