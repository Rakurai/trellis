# Main acceptance plan

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

Archived 2026-12-15 at feature completion · branch `feature/main-acceptance/main` · story `docs/stories/main-acceptance/story.md`. The specification and notes are retired and recoverable from Git history before this commit.

## Outcome

The operator accepts a completed baseline and reopens revision 1 with its original source and evidence.

## Route

### Open the result inside the workspace layout · Accepted

The result opens in the workspace region beside the sidebar and conversation, keeps its `/results/:attemptId` link, and is recorded as a viewed location the project root can return to. Issue #165 (tasks #166, #167), PR #168, merged after independent review. Left open: moving between `/integration` and a result remounts the workspace and resets panel collapse state, and scroll position is checked indirectly.

### Accept a baseline as Main revision 1 · Accepted

The acceptance read, the accept command, the revision commit on `main`, idempotent and interleaved retries, the refusal reasons, the revision view at `/main/revisions/:number`, and Main's entry in the sidebar and header, proven against the substitute engine. Issue #169 (tasks #171 to #174), PR #181, merged after independent review with no blocking findings.

### Authority and retention proof · Accepted

Issue #182, PR #194. Only explicit operator acceptance advances Main. The revision survives removal of the engine’s working directory.

## Decisions settled by the lead on 2026-12-15

- **Main is the `main` branch.** The alternative was a dedicated ref such as the proposal ref, which never touches the checkout. The branch was chosen because the architecture records accepted revisions in Git branches and later forks and integrations branch from Main. Only the ref moves when `main` is not checked out. When it is, the advance refuses before changing anything if it would overwrite a working file.
- **An interrupted attempt cannot be accepted.**
- **Viewed results and revisions are recorded locations**, so the root address returns to them.

[Operator choice](../optimus-project/story.md) also covers failed and unverified checks. Missing images remain visible as gaps.
