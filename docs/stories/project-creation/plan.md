# Slice plan: Project creation, inspection and history

Branch `feature/project-creation/main`. Source `docs/stories/project-creation/story.md`. The approved specification stays in the feature branch history before its retirement.

| # | Slice | State |
|---|---|---|
| 1 | Reader corrections: the fixture refreshed from Optimus `fdd970f`, supplied inputs as a path or an ordered list, an edit with no summary, the restored paging regression test, and the reader's place kept when new activity arrives. | merged (PR #432, issue #425, tasks #427 to #429) |
| 2 | Open, create and show the project from Optimus. The project is opened and created through `status`, `schema` and `start` against the fake `clo`, with the plugin choice and optional starting artifact. The branch tree, origins, default branch and current workflows come from `status`. The OS-level studio lock and Trellis's own data move to `.trellis/`. Git discovery, the Git branch listing, branch create and delete, the run-lock probe, commit counts, the experiment's Git tracking and the Git-polling watcher are removed. Approve & Go and Stop for a change keep working on a branch Optimus lists. | merged (PR #441, issue #433, tasks #434 to #440) |
| 3 | Listed operations and the rest: Approve & Go and Approve are offered only where Optimus lists them for the branch (PRD B2). 404 `BRANCH_NOT_FOUND` for an unknown branch on history, with a tree refresh. Attachment retention pinned by a test. The slice 2 review's findings: the `status` read in an async handler and the missing refresh tests. | merged (PR #446, issue #442, tasks #443 to #445) |

**Why slices 2 and 3 changed.** The first plan put open and create in slice 2 and the branch tree in slice 3. The branch list was read from Git, so a project created without Git would open with no branches, and Git discovery could not be removed without moving the list. Slice 2 therefore carried the tree with the open, and slice 3 the operations.

**Reviews.** Each slice had an independent review with no blocking finding: slice 1 `ae439d1..8fe18b3`, slice 2 `a53babb..b796d7f`, slice 3 `37034d1..56040a8`. The whole-feature review of `a0c8cba..942176c` (the head includes a merge of the download-workflow feature from `main`) found no blocking defect against the approved specification. Its findings, with the gaps the feature leaves, are in `notes.md`.

**Gaps carried.** PRD T5 (an external change appears) and the watch-path refresh stay unmet until `s-change`, as the roadmap orders. PRD T18 and story criteria 7 and 8 cannot be exercised until `s-branch` and `s-explore` wire Integrate and Explore. Approve is unreachable until `s-branch` writes an integration link.
