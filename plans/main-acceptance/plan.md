# Main acceptance plan

As of 2026-12-15 · branch `feature/main-acceptance/main` at `43e4ba4` · spec `plans/main-acceptance/spec.md`

## Outcome

The operator reviews a qualifying baseline result, accepts it as Main revision 1, and reopens that revision from a stable link inside the sidebar, workspace and conversation layout. Accepting never submits a render and never advances Main twice.

## Route

### Open the result inside the workspace layout · Proposed next

The result opens in the workspace region beside the sidebar and conversation, keeps its `/results/:attemptId` link, and is recorded as a viewed location the project root can return to. No acceptance behavior yet. Moving it first gives the later slices their home and makes the layout change reviewable alone.

- **Requires** the existing result view and location store only. Rebase onto `feature/live-baseline/main` if it has merged, since both change the result view.

### Accept a qualifying result as Main revision 1 · Tentative

The acceptance read, the accept command, the revision commit on `main`, idempotent and interleaved retries, the refusal reasons, the revision view at `/main/revisions/:number` and Main's entry in the sidebar and header. Proven against the substitute engine shaped to qualify.

- **Requires** the layout slice.

### Authority, retention and trust proof · Tentative

The cross-cutting evidence: no other operation advances Main or starts a render, the revision survives removal of the engine's working files and shows a missing image as unavailable, and a planted trusted value appears nowhere. Folded into the acceptance slice if it stays small, and kept separate if the acceptance slice grows.

- **Requires** the acceptance slice.

## Decisions settled by the lead on 2026-12-15

- **Main is the `main` branch.** Only the ref moves when `main` is not checked out. When it is, the advance refuses before changing anything if it would overwrite a working file.
- **An interrupted attempt cannot be accepted.**
- **Viewed results and revisions are recorded locations**, so the root address returns to them.
