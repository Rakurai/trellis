# Notes: Project creation, inspection and history

## For the project planner

- Add to the sibling ledger in `plans/roadmap.html`, for Optimus: pin the shape of the plugin list that `schema` returns for `start`. Trellis assumes an enum in the `plugin` field, with the first entry as the default. No issue is filed.
- Correct the roadmap's "the lock file ... go": the PRD (P1) keeps one studio per project, and this feature replaces the lock with an OS-level lock in `.trellis/`.
- The roadmap lists "run tracking" as going here. The change path's pid-based running check stays until `s-change`, which already lists it as removed there.

## Open for slice design

- Whether the integration bar and Approve can be reached at all after the move to `.trellis/`. They need an `integrates` link on a thread, which only branch create wrote.
- Which operations Optimus lists on `status` branches versus history items, and which of them Trellis has wired.
- The fake `clo` has no `status`, `schema` or `initial_artifact` today.
- Whether a second studio's refusal needs a message beyond the lock holder being another process.
