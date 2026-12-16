# Main acceptance plan

As of 2026-12-15 · branch `feature/main-acceptance/main` at `cc55679` · spec `plans/main-acceptance/spec.md`

## Outcome

The operator reviews a qualifying baseline result, accepts it as Main revision 1, and reopens that revision from a stable link inside the sidebar, workspace and conversation layout. Accepting never submits a render and never advances Main twice.

## Route

### Open the result inside the workspace layout · Accepted

The result opens in the workspace region beside the sidebar and conversation, keeps its `/results/:attemptId` link, and is recorded as a viewed location the project root can return to. Issue #165 (tasks #166, #167), PR #168, merged into the feature branch after independent review. The only observations left open are that moving between `/integration` and a result remounts the workspace, resetting panel collapse state, and that scroll position is checked indirectly.

### Accept a qualifying result as Main revision 1 · Accepted

The acceptance read, the accept command, the revision commit on `main`, idempotent and interleaved retries, the refusal reasons, the revision view at `/main/revisions/:number` and Main's entry in the sidebar and header. Proven against the substitute engine shaped to qualify. Issue #169 (tasks #171 to #174), PR #181, merged after independent review with no blocking findings. Three non-blocking findings pass to the next slice: an unexplained `type: ignore`, a working-file conflict told from a write failure by matching Git's English text, and the verdict list written twice in the result and revision views. Known limits: a placeholder-scored result cannot be produced in tests until the live baseline feature adds the label, and `main` checked out in a linked worktree is not handled.

### Authority, retention and trust proof · Authorized

The cross-cutting evidence for criteria 5, 6, 9 and 10: no other operation advances Main or starts a render, including every agent tool and the full approve, run and run-again flow; the revision survives removal of the engine's run directory; and a planted trusted value appears in no revision blob, response, error or log. The revision view's unavailable-image display belongs to the acceptance slice. This slice adds the proof and fixes any gap it finds.

- Issue #182.
- **Requires** the acceptance slice, now merged. Check `origin/main` before design and rebase if the live baseline or idle fork feature has merged.

## Decisions settled by the lead on 2026-12-15

- **Main is the `main` branch.** Only the ref moves when `main` is not checked out. When it is, the advance refuses before changing anything if it would overwrite a working file.
- **An interrupted attempt cannot be accepted.**
- **Viewed results and revisions are recorded locations**, so the root address returns to them.
