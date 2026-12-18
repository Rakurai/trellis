# Idle fork plan

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

As of 2026-12-15 · feature branch `feature/idle-fork/main` · spec `plans/idle-fork/spec.md` (retired at completion; recoverable from Git history, with its durable meaning in `docs/architecture.md` and `docs/model.md`).

## Outcome

From a recorded result, including a baseline that was never accepted, the operator opens an idle workspace that holds the result's exact workflow, evaluation and output references and the conversation through its recorded position. The operator continues that conversation, changes only the fork's proposal, lists and renames forks. Forking never submits a render and never changes the source or Main.

## Route

### Fork a recorded result into an idle workspace — Accepted

Issue #170, children #177 to #180, PR #183. Open the idle workspace with the selected attempt, copied conversation prefix, fork divider and original output references.

### Continue the conversation in the fork — Accepted

Issue #184, children #191 to #193, PR #197. Review approved it. The fork's first message starts a fresh agent session carrying the rendered prefix, later messages resume it, and an instruction saves a version on the fork's line only.

### List forks, rename them and prove reopen — Accepted

Issue #198, children #200 and #201, PR #202. Review approved it. The sidebar lists forks, one command renames a fork's title, a damaged record is a visible failure, and the whole surface is proven to start no render.

The [story](story.md) covers Studio attempts. Starting from a Main revision remains a [separate candidate](../../../plans/roadmap.html#s-forkmain). A missing image can be marked unavailable. A missing attempt record prevents resolving the origin. Real agent continuation from a copied prefix remains unverified.
