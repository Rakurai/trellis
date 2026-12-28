# Slice plan: Project creation, inspection and history

Branch `feature/project-creation/main`. Source `docs/stories/project-creation/story.md`. Specification `plans/project-creation/spec.md`.

| # | Slice | State |
|---|---|---|
| 1 | Reader corrections, in the roadmap's order: the fixture refreshed from Optimus's current example, supplied inputs as a path or an ordered list, an edit with no summary, the restored paging regression test, and the reader's place kept when new activity arrives. | next, not published |
| 2 | Open and create through `status`, `schema` and `start` against the fake `clo`, with the plugin choice and optional starting artifact. The OS-level studio lock in `.trellis/`, and Trellis's own data moved there. Git discovery and the run-lock probe removed. | tentative |
| 3 | The branch tree, origins, default branch, current workflows and listed operations from `status` and history. Git branch listing, create, delete, commit counts and Git run tracking removed. 404 for an unknown branch. Attachment retention. | tentative |

Slices 2 and 3 stay tentative until slice 1 merges. Slice 3 may split if design finds it too large, since it carries the removal of Git-based code and the replacement of the branch list.

**Gap carried.** PRD T5 stays unmet until `s-change`, as the roadmap orders. It is not a new decision.
