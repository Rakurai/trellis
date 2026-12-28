# Slice plan: Project creation, inspection and history

Branch `feature/project-creation/main`. Source `docs/stories/project-creation/story.md`. Specification `plans/project-creation/spec.md`.

| # | Slice | State |
|---|---|---|
| 1 | Reader corrections: the fixture refreshed from Optimus `fdd970f`, supplied inputs as a path or an ordered list, an edit with no summary, the restored paging regression test, and the reader's place kept when new activity arrives. | merged (PR #432, issue #425, tasks #427 to #429) |
| 2 | Open, create and show the project from Optimus. The project is opened and created through `status`, `schema` and `start` against the fake `clo`, with the plugin choice and optional starting artifact. The branch tree, origins, default branch and current workflows come from `status`. The OS-level studio lock and Trellis's own data move to `.trellis/`. Git discovery, the Git branch listing, branch create and delete, the run-lock probe, commit counts, the experiment's Git tracking and the Git-polling watcher are removed. Approve & Go and Stop for a change keep working on a branch Optimus lists. | merged (PR #441, issue #433, tasks #434 to #440) |
| 3 | Listed operations and the rest: Approve & Go and Approve are offered only where Optimus lists them for the branch (PRD B2). 404 `BRANCH_NOT_FOUND` for an unknown branch on history, with a tree refresh. Attachment retention pinned by a test. The slice 2 review's findings: the blocking `status` read in an async handler and the missing refresh tests. | next, not published |

**Why slices 2 and 3 changed.** The first plan put open and create in slice 2 and the branch tree in slice 3. The branch list is read from Git today, so a project created without Git would open with no branches, and Git discovery cannot be removed without moving the list. Slice 2 therefore carries the tree with the open, and slice 3 carries the operations. The spec's scope and criteria are unchanged.

**Slice 1.** Independent review of `ae439d1..8fe18b3` found R1 to R5 met, with no blocking finding. Limitations are in the PR: the reader's-place fix has run only in jsdom, and a layout shift above the reader that fires no scroll event can cause one small jump. Both carry to the feature review.

**Gap carried.** PRD T5 stays unmet until `s-change`, as the roadmap orders. It is not a new decision.

**Slice 2.** Independent review of `a53babb..b796d7f` found R1 to R7 met, no blocking finding, and no test protection lost. Its non-blocking findings go to slice 3 or the feature review: the `status` read on a miss blocks the event loop, the refresh paths lack tests, `change.out` and `change.err` hold Optimus's raw output in `.trellis/`, and `thread.py` parent links, the `write_card` kind and the bar's "Main" wording are leftovers. Approve is unreachable until `s-branch`.

**PRD T18.** Neither Integrate nor Explore is wired in Trellis after slice 2, so the scenario cannot be exercised until `s-branch` and `s-explore` wire them. Slice 3 gates the two operations that exist. Record the scenario as unmet until then.
