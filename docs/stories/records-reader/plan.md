# Slice plan: Cards from Optimus's records

Branch `feature/records-reader/main`. All three slices merged.

| # | Slice | State |
|---|---|---|
| 1 | Change and setup cards from `clo history` and `clo show`, paged newest first, on the branch list and card detail, against the fixtures. Unreadable record handled. | merged (PR #357, issue #353) |
| 2 | Exploration cards: one card per exploration with nested tries, abandoned tries with stage and reason, stop reason and target status, collapsed once applied. | merged (PR #361, issue #358) |
| 3 | Evidence through `clo evidence` with integrity states and error category and code on cards; delete the trailer and file-layout readers. | merged (PR #366, issue #362) |

Whole-feature review of `dbafb6c..ba500cb` found the feature supported. Issues: #353, #358 and #362, with child tasks #354, #355, #356, #359, #360, #363, #364 and #365. The decisions and gaps recorded in the feature notes (retrievable at commit `ba500cb` as `plans/records-reader/notes.md`) are carried into the feature PR and the code's tests and fixtures; the story and `docs/architecture.md` own the surviving behavior.
