# Notes: Project creation, inspection and history

Working notes kept after the feature merged. The PRD owns behavior and `story.md` the acceptance criteria. The approved spec and its audit stay in the feature branch history before its retirement.

## For the project planner

- Add to the sibling ledger in `plans/roadmap.html`, for Optimus: pin the shape of the plugin list that `schema` returns for `start`. Trellis assumes an enum in the `plugin` field, with the first entry as the default. No issue is filed.
- The fake `clo` writes `.trellis/` into the project's `.gitignore` on start. The contract does not say Optimus tolerates an untracked `.trellis/` in its own checks; ask.
- Correct the roadmap's "the lock file ... go": the PRD (P1) keeps one studio per project, and this feature replaced the lock with an OS-level lock in `.trellis/`.
- Optimus's `integrate`, `validate` and `schema row-kinds|plugin`, which Approve and the change draft still call, are not in the caller contract's command table.
- Contract reading to confirm with Optimus: Trellis offers Approve only where the default branch lists `integrate`, and Approve & Go only where a branch lists `change`. Whether the source card's own `integrate` should also be required is open.

## Whole-feature review findings, with their disposition

Review of `a0c8cba..942176c`: no blocking defect against the approved specification.

- **`list_branches` blocks the event loop.** It calls `open_cards.running()` directly, and when a held run has just ended that runs a blocking `clo status`. The slice 3 change moved the other `status` reads off the loop. Wrap this call in a thread. Small impact: the one-second loop usually wins the race.
- **`main` assumed as a name.** `Cards.tsx` empty-state text, the integration bar, `open_card.py`, `lifecycle.py` and `agent/tools.py` still say "Main". `default_branch` should supply the name.
- **Reusing a branch name.** B1 says it starts a fresh conversation. A conversation is retired only on Approve, so a branch discarded outside Trellis and recreated under the same name finds the old thread. Nothing retires conversations for branches missing from `status`.
- **Leftovers.** `thread.py` parent links and `Branches.retire`'s parent handling have no writer since branch create went. They return with `s-branch`. `write_card` still takes `kind: "change"`.
- **The project's name.** The caller contract's `Project` carries `project`, so the earlier claim that `status` has no name was wrong. The view still uses the folder's name; reading `project` is a small follow-up.
- **The agent and absent actions.** B2 says the agent can explain an absent action. Its tools never carry `actions`.
- **Not run.** Nothing ran against a real Optimus or in a browser. The reader's place (criterion 3) and the page redirects are verified in jsdom only.

## Decisions the lead owes

- **Criteria 7, 8 and 12.** Story criterion 7 (PRD T18) cannot be exercised, 8 holds only vacuously, and 12 says Approve works while nothing can offer it. The plan records each as a known gap. The story's wording is unchanged.
- **Stored Optimus output.** `change.out` and `change.err` hold Optimus's raw output from Approve & Go and may carry absolute paths. `docs/architecture.md` records this. Decision 9 and criterion 11 say no stored document holds a project path from an Optimus response. Either accept the exception or keep only the commit and the error document's fields.
- **Trellis-computed paths.** `change.request.json` holds absolute attachment paths that Trellis computed. The test scans only for Optimus-supplied paths.
