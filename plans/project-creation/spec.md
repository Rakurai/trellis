# Specification: Project creation, inspection and history

- **Story.** `docs/stories/project-creation/story.md` (written from the lead's agreement in this session, 2026-12-28). Roadmap item `s-project`.
- **Feature branch.** `feature/project-creation/main`, base `d489a5c` on `main`.
- **Worktree.** `.claude/worktrees/feature-project-creation`, created by the workflow.
- **Slice plan.** `plans/project-creation/plan.md`, retained at completion in `docs/stories/project-creation/`.
- **Authority.** PRD B1, B2, K1, P1, P2, R1, R3, T18 and the caller contract in the Optimus repository. The PRD wins over the roadmap where they differ.

## Decisions approved by the lead

1. **Verification.** Fake `clo` only. It gains `status`, `schema` (for the plugin list) and `start` with an optional starting artifact, built from the contract's types. The story and the PR say nothing ran against a real Optimus.
2. **Order.** Start with the roadmap's corrections: refresh `tests/fixtures/caller/iteration-more.json` from Optimus's current example, fix the card reader (`iteration_documents.py` input type and optional edit summary, with `IterationCard.tsx`), restore the paging regression test, and keep the reader's place.
3. **Project test.** Trellis asks through `status` and `NOT_A_PROJECT`.
4. **Plugin list.** Assumed to be an enum in the `plugin` field of the `start` form from `schema`. The first entry is the default. The shape is the contract's gap. The request that Optimus pin it goes to the project planner in the handoff, for the sibling ledger. `plans/roadmap.html` is not edited here and no issue is filed.
5. **One studio.** A Trellis-owned lock in `.trellis/`, an operating-system file lock that the system releases when the process exits. It holds no process id. The Optimus `run.lock` probe goes. The roadmap's "the lock file goes" sentence is corrected by the lead.
6. **No migration.** `.git/trellis-studio/` is untouched and unread. Conversations, drafts and attachments are in `.trellis/`.
7. **Unknown branch.** Optimus's `NOT_FOUND` on history becomes 404 `BRANCH_NOT_FOUND`, and the tree refreshes.
8. **Live refresh.** Deferred to `s-change`, with no Refresh control. PRD T5 stays unmet until then, which is the roadmap's order and not a new decision.
9. **Paths.** Read from each response and never stored. An attachment stays at its path while any retained card uses it.

## Which actions stay and which go

The test the lead set: an action that needs only what Optimus supplies (a branch name, iteration ids, its own listed actions) plus its earlier transport stays and is shown only where Optimus lists it. An action that reads Git goes, and its later item brings it back. Findings from the code at `d489a5c`:

| Action | Code | Verdict | Reason |
|---|---|---|---|
| Branch tree and selection | `branches.py` `tips()` | Goes, replaced | Runs `git for-each-ref`. The tree comes from `status`. |
| Branch create | `lifecycle.create` | Goes | `git check-ref-format`, `git branch`, `_holder` with `git for-each-ref --contains` and `rev-list`. Returns with `s-branch` on Optimus's `branch`. |
| Branch delete | `lifecycle.delete`, `open_cards.delete_branch` | Goes | `git branch -D`. Returns as Discard in `s-branch`. |
| Approve (history check) | `lifecycle._has_images`, `approve` | Stays | Reads only history through Optimus and calls `clo integrate` on the earlier transport. Its branch list moves to `status`. |
| Approve (reachability) | `Branches.integrates` | Stays, but unreachable for now | Needs a thread record with an `integrates` link. Records are in `.git/trellis-studio/` and are not read, and branch create, which wrote them, goes. No branch offers Approve until the integration item brings the link back. The lead should know this. |
| Approve & Go (change) | `open_card._approve`, `submit` for kind `change`, `Optimus.validate`, `Optimus.change` | Stays | Needs the branch name, the draft and Optimus's `validate` and `change`. Its pid-based running check is not Git, so it stays until `s-change` replaces it, as that item states. This is the only way to start a change meanwhile. |
| Stop (change) | `open_card.stop` | Stays | Signals the recorded process and needs no Git. `s-change` replaces it. |
| Experiment launch and its tracking | `open_card.submit` for the other kind, `_files`, `_with_difference`, `_derive`, `adopt` and `refresh` for it, `lock_held` | Goes | Uses `count_after`, `workflow_difference`, `git.file` and the run-lock probe. Returns with `s-explore`. |
| Run tracking by commit count | `ProjectGit.count_after` and `commits_after` | Goes | Git. |
| Studio-level lock | `project_store.LOCK_FILE` | Replaced | Moves to `.trellis/` as an operating-system lock, with no process id. |
| Watcher | `watcher.watch` polling Git refs | Goes | Reads Git. Live refresh returns with `s-change`. |
| Conversations, drafts, attachments, agent | `thread.py`, `attachments.py`, `agent/` | Stay, moved | Trellis's own data. Their root moves to `.trellis/`. The agent's operations that read Git (`studio_operations.py` uses `ProjectGit`) move to `status` and history. |

To confirm in slice design: whether anything else in `agent/` or the frontend reads a branch's Git tip (`BranchView.tip`, `branching.ts`) and whether the integration bar needs a link that survives. A discrepancy goes to the lead, not into the code.

## Constraints

- Trellis is a view: it trusts Optimus's `status` and does not read Git.
- Optimus's errors show as supplied: message, code, affected item and phase (R4).
- Loopback checks and the file-serving rule of the card feature stay unchanged.
- No migration code, and nothing reads `.git/trellis-studio/`.

## Contract gaps the plan carries

1. The `schema` listing of plugins is unspecified (decision 4).
2. `history` for an unknown branch is `NOT_FOUND` in the contract and `BRANCH_NOT_FOUND` on Optimus main today. Trellis maps both.
3. Optimus's `status` and its new transport are documented and not built.
4. Contract `actions` on branches come from `status`, and on iterations and explorations from the history items.

## Audit findings from slice 2 design (2026-12-28)

The designer of slice 2 (issue #433) checked the table against the code. Each applies the lead's test (Optimus-supplied inputs and its earlier transport stay, Git readers go). They extend the table and are recorded here for the lead to confirm or reverse.

1. **Experiment draft goes with experiment launch.** `write_card kind=experiment`, `goal.py`, `policy.default.yaml`, `start_draft`, the agent prompt text and the card UI's experiment variant can never be submitted once launch goes, and `s-explore` builds a different draft. Task #439 removes them.
2. **A Git-free completion loop replaces the watcher for Approve & Go.** The watcher goes, but a change's completion needs a signal. Task #436 keeps a loop on Trellis's own state (the held process and open cards) that re-reads `status` and publishes `branches` when the run ends. It reads nothing from Git, and does not watch work started elsewhere (that is `s-change`).
3. **The integration bar's "Start again" and `branching.ts` go.** Both call branch create and delete. Task #438 removes them.
4. **The agent's `read_file` stops reading Git.** It ran `git show` on `workflow.json`, `goal.yaml` and `clo/policy.yaml`. Only the workflow has an Optimus equivalent, a card's `artifact`. Task #439 replaces it with `read_workflow` and drops the goal and policy reads.
5. **`default_branch` replaces the assumed `main`.** `MAIN`, the label "Main" and the redirect give way to `status`'s `default_branch`. A branch is labelled by its own name with a "Default" mark.
6. **Criterion 12 lands in slice 3.** In this slice Approve & Go and Approve work on any branch `status` lists. Showing them only where Optimus's `actions` list them is slice 3.
7. **Contract gaps for the project planner.** The fake writes `.trellis/` into the project's `.gitignore` on start, and the contract does not say Optimus tolerates an untracked `.trellis/`. `status` carries no project name, so the view uses the folder name. Approve calls `clo integrate`, and the change draft calls `clo validate` and `clo schema row-kinds|plugin`. None of these is in the caller contract's command table.
