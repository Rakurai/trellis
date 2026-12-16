# Main acceptance plan

> Historical record of a completed feature. Process choices it mentions (validation tiers, merge authority, worker routing, test editing) are superseded by `docs/agents/workflow.md` and poc-workflow `a905f7d` (2026-12-16). Do not treat them as current rules.

Archived 2026-12-15 at feature completion · branch `feature/main-acceptance/main` · story `docs/stories/main-acceptance/story.md`. The specification and notes are retired and recoverable from Git history before this commit.

## Outcome

The operator reviews a qualifying baseline result, accepts it as Main revision 1, and reopens that revision from a stable link inside the sidebar, workspace and conversation layout. Accepting never submits a render and never advances Main twice.

## Route

### Open the result inside the workspace layout · Accepted

The result opens in the workspace region beside the sidebar and conversation, keeps its `/results/:attemptId` link, and is recorded as a viewed location the project root can return to. Issue #165 (tasks #166, #167), PR #168, merged after independent review. Left open: moving between `/integration` and a result remounts the workspace and resets panel collapse state, and scroll position is checked indirectly.

### Accept a qualifying result as Main revision 1 · Accepted

The acceptance read, the accept command, the revision commit on `main`, idempotent and interleaved retries, the refusal reasons, the revision view at `/main/revisions/:number`, and Main's entry in the sidebar and header, proven against the substitute engine shaped to qualify. Issue #169 (tasks #171 to #174), PR #181, merged after independent review with no blocking findings.

### Authority, retention and trust proof · Accepted

No other operation advances Main or starts a render, including every agent tool and the full approve, run and run-again flow. The revision survives removal of the engine's run directory, and a planted trusted value appears in no revision blob outside the two approved proposal blobs, and in no response, error or log. The slice also fixed the three findings from the acceptance review: an unexplained `type: ignore`, a working-file conflict classified by Git's English text (Git now runs with `LC_ALL=C`), and the duplicated verdict list. Issue #182 (tasks #185, #186), PR #194, merged after independent review (PASS).

## Decisions settled by the lead on 2026-12-15

- **Main is the `main` branch.** The alternative was a dedicated ref such as the proposal ref, which never touches the checkout. The branch was chosen because the architecture records accepted revisions in Git branches and later forks and integrations branch from Main. Only the ref moves when `main` is not checked out. When it is, the advance refuses before changing anything if it would overwrite a working file.
- **An interrupted attempt cannot be accepted.**
- **Viewed results and revisions are recorded locations**, so the root address returns to them.

## Follow-up for planning

- **Workflow export and open in ComfyUI do not exist.** Story behavior line 14 says the operator can open the workflow in ComfyUI without accepting. An output's image is served from the attempt without involving Main, but there is no download control and no workflow export.
- **An accepted result's own review shows "Main already has revision 1"** with no link to that revision, so after a lost response the operator reaches it through the sidebar. Returning "already accepted as revision N" from the review is a small follow-up.
- **Verification gaps.** No backend test accepts a result with a missed optional target and then reads it from the revision (the review and the frontend cover it). No test reaches an unreadable Main at the review and accept routes. A failed rollback of the ref is not detected and would still say nothing changed. Both the layout and the acceptance flow have no browser-tier scenario.
- **Placeholder label.** A placeholder-scored result cannot be produced in tests until the live baseline feature adds the label. An unverified required check stands in.
- **Linked worktrees.** `main` checked out in a linked worktree is not handled.
