# Slice plan: Project creation, inspection and history

Branch `feature/project-creation/main`. Source `docs/stories/project-creation/story.md`. Specification `plans/project-creation/spec.md`.

| # | Slice | State |
|---|---|---|
| 1 | Reader corrections: the fixture refreshed from Optimus `fdd970f`, supplied inputs as a path or an ordered list, an edit with no summary, the restored paging regression test, and the reader's place kept when new activity arrives. | merged (PR #432, issue #425, tasks #427 to #429) |
| 2 | Open, create and show the project from Optimus. The project is opened and created through `status`, `schema` and `start` against the fake `clo`, with the plugin choice and optional starting artifact. The branch tree, origins, default branch and current workflows come from `status`. The OS-level studio lock and Trellis's own data move to `.trellis/`. Git discovery, the Git branch listing, branch create and delete, the run-lock probe, commit counts, the experiment's Git tracking and the Git-polling watcher are removed. Approve & Go and Stop for a change keep working on a branch Optimus lists. | next, not published |
| 3 | Listed operations and the rest: an operation shows only where Optimus lists it and Trellis has it wired (PRD T18), 404 for an unknown branch with a tree refresh, and attachment retention. | tentative |

**Why slices 2 and 3 changed.** The first plan put open and create in slice 2 and the branch tree in slice 3. The branch list is read from Git today, so a project created without Git would open with no branches, and Git discovery cannot be removed without moving the list. Slice 2 therefore carries the tree with the open, and slice 3 carries the operations. The spec's scope and criteria are unchanged.

**Slice 1.** Independent review of `ae439d1..8fe18b3` found R1 to R5 met, with no blocking finding. Limitations are in the PR: the reader's-place fix has run only in jsdom, and a layout shift above the reader that fires no scroll event can cause one small jump. Both carry to the feature review.

**Gap carried.** PRD T5 stays unmet until `s-change`, as the roadmap orders. It is not a new decision.
