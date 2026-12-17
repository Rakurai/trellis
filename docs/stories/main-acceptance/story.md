# Accept a qualifying baseline as Main revision 1

## Outcome

The operator reviews a recorded baseline result and, if it qualifies, accepts it as Main revision 1. Main then holds an accepted workflow with its evaluation and the evidence that qualified it. The operator can reopen that revision and trace it to its workflow, evaluation version, outputs and source result. Accepting is the only way Main advances, and nothing else changes it.

## Behavior

- A result that qualifies shows an **Accept baseline as Main** action. A result that does not qualify, or whose required checks are unverified, cannot be accepted, and the reason is given in words. A missed optional target stays visible at acceptance and does not stop it.
- Accepting is an explicit operator action that authorizes only the displayed result. It shows the workflow, the evaluation version and the evidence it will publish before it takes effect. It never submits a render.
- Main begins with zero revisions. This feature creates revision 1 only. Later revisions arrive through integration.
- Revision 1 records the accepted workflow and its commit, the approved evaluation version, the qualifying evidence, the source result and the conversation position that result came from.
- Retrying the same acceptance, including after a failure or a restart, returns the same revision and never advances Main twice. Two interleaved acceptances produce one revision.
- Accepting leaves the other outputs and results of the attempt in the project. Declining to accept changes nothing. Downloading an output and opening the workflow in ComfyUI belong to their own feature.
- A Main revision has a stable link that reopens the same view after rename, restart and reopen. It shows the revision, its evidence and its source result, and links back to that result.
- The result and revision views open inside the studio workspace layout: the project sidebar, the workspace and the conversation panel. Main appears in the sidebar with its revision. The result keeps its stable link. Viewing a result or a revision makes it the project's last location.
- An interrupted attempt cannot be accepted, because the engine never reported an end, and the reason is given in words.
- An acceptance that cannot complete, because the source result changed, its artifacts are gone or the write failed, explains why in words, leaves Main unchanged and leaves the project usable.
- Results, errors and logs follow the trusted-content boundary.

## Acceptance criteria

1. Accepting a qualifying baseline publishes Main revision 1, and the revision reopens from a stable link with its workflow, evaluation version, evidence, source result and conversation position.
2. A result that does not qualify, or whose required checks are unverified, cannot be accepted, and the reason is shown.
3. A missed optional target stays visible on the acceptance and the revision, and does not prevent acceptance.
4. Retrying acceptance of the same result, including after a restart, returns the same revision. Two interleaved acceptances produce one revision.
5. Acceptance shows the workflow, evaluation version and evidence before it takes effect, and no operation other than the operator's acceptance advances Main, including every agent tool call.
6. Accepting never starts a render.
7. A failed acceptance leaves Main unchanged, explains the cause, and leaves the project usable. After it, acceptance can be retried.
8. Main's revision and the result both open inside the sidebar, workspace and conversation layout, and their stable links reopen the same view after rename, restart and reopen. Viewing either one makes it the project's last location, so the project root returns to it.
9. The accepted revision and its evidence remain available after the engine's working files are gone, and a missing artifact shows as unavailable.
10. A distinctive trusted value appears in no revision, error message or log.

## Delivered status

Criterion 2 is superseded in operation. Quality has no veto, so the operator can accept a completed result whose required checks failed or are unverified. The review shows every failed, unverified or unavailable check before acceptance takes effect. An interrupted attempt still cannot be accepted. The criteria and behavior above are kept as written for the original feature.

## Scope boundaries

- Excludes branching from a result or revision. That is the idle fork feature.
- Excludes revisions after the first, and integration, decline and revalidation.
- Excludes meaningful scoring. A result scored by a placeholder has unverified checks and cannot be accepted. Accepting a real baseline therefore waits for real scoring, and the flow is proven here with a test substitute.
- Excludes a persistent collection of selected images.

## Open questions

None for this feature. Main's revisions are stored in the project repository, and the sidebar shows Main as `Main · revision N` or `Main · empty`. The persistent image collection decision is open and does not block this feature.
