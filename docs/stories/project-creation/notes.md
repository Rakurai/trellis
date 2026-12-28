# Notes: Project creation, inspection and history

Feature handoff. The PRD owns behavior and `story.md` the acceptance criteria. The approved spec and its audit stay in the feature branch history before its retirement.

## For the project planner

- Add to the sibling ledger in `plans/roadmap.html`, for Optimus: pin the shape of the plugin list that `schema` returns for `start`. Trellis assumes an enum in the `plugin` field, with the first entry as the default. No issue is filed.
- Optimus #407 implements Git-free start, status, history and show. No Git ignore change is needed. The fake still uses Git for its fixtures.
- Correct the roadmap's "the lock file ... go": the PRD (P1) keeps one studio per project, and this feature replaced the lock with an OS-level lock in `.trellis/`.
- Optimus's `integrate`, `validate` and `schema row-kinds|plugin`, which Approve and the change draft still call, are not in the caller contract's command table.
- The caller contract distinguishes a receiving branch from a supplying iteration. Check both when wiring Integrate.

## Whole-feature review findings, with their disposition

Review of `a0c8cba..942176c`: no blocking defect against the approved specification.

- Branch listing and status reads run in worker threads. A failed refresh prevents stale actions until a retry succeeds.
- **`main` assumed as a name.** The integration bar, `open_card.py`, `lifecycle.py` and `agent/tools.py` still say "Main". `default_branch` should supply the name.
- Detecting reuse of a branch name while Trellis was closed is out of scope.
- **Leftovers.** `thread.py` parent links and `Branches.retire`'s parent handling have no writer since branch create went. They return with `s-branch`. `write_card` still takes `kind: "change"`.
- The workspace uses the project name and starting workflow from Optimus. Activity already in progress appears on open. Live updates and external Stop remain with `s-change`.
- **The agent and absent actions.** B2 says the agent can explain an absent action. Its tools never carry `actions`.
- A Chromium check with mocked responses confirmed the reader stayed in place when a prepended image loaded late. Redirects were checked in jsdom. No real Optimus ran.

## Remaining scope

- Criteria 7 and 12 depend on the later branch and exploration controls for Explore, Integrate and a reachable integration branch. Criterion 8 has coverage for an unwired action beside a wired one.
- Until `s-change` replaces the temporary transport, `change.out`, `change.err` and `change.request.json` may contain absolute paths. Never use retained paths to resolve a workflow after moving a project. This remains a limitation against criterion 11.
