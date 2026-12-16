# Idle fork plan

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

As of 2026-12-15 · feature branch `feature/idle-fork/main` · spec `plans/idle-fork/spec.md` (retired at completion; recoverable from Git history, with its durable meaning in `docs/architecture.md` and `docs/model.md`).

## Outcome

From a recorded result, including a baseline that was never accepted, the operator opens an idle workspace that holds the result's exact workflow, evaluation and output references and the conversation through its recorded position. The operator continues that conversation, changes only the fork's proposal, lists and renames forks. Forking never submits a render and never changes the source or Main.

## Route

### Fork a recorded result into an idle workspace — Accepted

Issue #170, children #177 to #180, PR #183. Independent review found it supported. **Branch from here** opens `/forks/:forkId` with its linked origin, the inherited proposal version, the output slots with unavailable ones marked, the copied prefix, the fork divider and the unknown-position notice. This slice proved the storage decisions: the copied prefix, the fork's own proposal line and the record-last creation.

### Continue the conversation in the fork — Accepted

Issue #184, children #191 to #193, PR #197. Review approved it. The fork's first message starts a fresh agent session carrying the rendered prefix, later messages resume it, and an instruction saves a version on the fork's line only.

### List forks, rename them and prove reopen and trust — Accepted

Issue #198, children #200 and #201, PR #202. Review approved it. The sidebar lists forks, one command renames a fork's title, a damaged record is a visible failure, and the whole surface is proven to start no render and carry no trusted value.

## Decisions

All settled by the lead on 2026-12-15 and recorded in `docs/architecture.md` and `docs/model.md`.

- The prefix is copied into the fork's own log, and the agent session is rebuilt from that log, never continued from the source's SDK session.
- A position past the source's log forks from the start with a notice, as an unknown position does. A running attempt is not forkable. One rename command is in scope.
- Main acceptance, live baseline and a test-suite reorganization merged to `main` while the feature was built, so the feature branch absorbed each by a merge commit. The only semantic collisions were Main acceptance's whole-studio authority test, which now also drives the fork routes and the rename, and the helpers the fork tests import, which moved to support modules.

## Whole-feature review

An independent reviewer traced all ten story criteria to code and tests across the slices and found every one supported, with no defect against the approved specification. Its findings and their disposition:

- **Test gap, fixed:** no test sent an unconfirmed approval for a fork-only version. `tests/test_fork_idle.py` now asserts `fork_is_idle` comes before the real-render confirmation.
- **Durable documents, fixed:** `docs/architecture.md` now states the idle refusal, the record contents, the rename rule and the damaged-record behavior.
- **Not changed, for the lead:** see the next section.

## Left open

- **Real agent from a rendered prefix.** Routine tests substitute the agent runtime and assert the prefix and the session handling. Whether the real agent continues sensibly from the rendered prefix is unverified and needs the lead's authorized smoke test.
- **Prefix size.** A long Integration conversation makes the first fork reply carry a large prefix. The feature does not summarize it, because a fork inherits the exact conversation. If a prefix exceeds the model's context the first reply fails like any reply. Candidates if it matters are a typed cap with a stated omission, or a recorded summary the operator can see.
- **A fork whose source attempt record is gone cannot open.** Its thread and proposal line survive, but the fork view resolves the origin from the attempt record. The story's criterion 8 covers missing artifacts, which are handled. Whether attempt-record loss must also be survivable is the lead's question.
- **Rename after the write.** `ForkService.rename` builds the response view after the atomic title write, so if that view fails (it needs the source attempt record gone or its run config unreadable, and the fork is then already unopenable) the title is saved, an error is shown and no event is announced until the next refetch.
- **Small items.** A fork request on an attempt still recorded as running is refused without reconciling the engine, and the refusal for an interrupted attempt with no retained result is worded as "no recorded result", which is slightly misleading. `ForkService.listing` builds a `StudioError` only to read its words, and output-slot availability is derived both in the fork service and in the result view, which is worth unifying if a third consumer appears.
- **Browser coverage.** No browser spec covers the fork flow. Fork behavior rests on web tests over a fake studio and backend tests over real routes and Git. The interrupted-fork case is tested by planting the leftover state, not by killing the process mid-write.
- **Forking from a Main revision is not delivered.** The story makes **Branch from here** available on a Main revision once one exists, and excludes it only until Main acceptance has merged. Main acceptance has now merged, so the story's condition is met, but the approved specification deferred it and this feature does not offer the action on the revision view. A revision records its source result's attempt and conversation position as the attempt recorded them, so the existing fork operation applies with no change of meaning, and the remaining work is the action on the revision view and a source resolved from the revision. Whether to add it to this feature or take it as a follow-up slice is the lead's decision.
