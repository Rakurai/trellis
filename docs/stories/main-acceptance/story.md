# Accept a baseline as Main revision 1

## Outcome

The operator chooses a completed baseline as Main revision 1 and can trace the accepted workflow back to its source result, evaluation and evidence.

## Behavior

- **Accept baseline as Main** shows the available evidence and any gaps. The operator decides whether to use this workflow, including when checks failed or were unverified.
- Accepting is an explicit operator action that authorizes only the displayed result. It shows the workflow, the evaluation version and the evidence it will publish before it takes effect. It never submits a render.
- Main begins with zero revisions. This feature creates revision 1 only. Later revisions arrive through integration.
- Revision 1 records the accepted workflow and its commit, the approved evaluation version, the recorded evidence, the source result and the conversation position that result came from.
- Retrying the same acceptance, including after a failure or a restart, returns the same revision and never advances Main twice. Two interleaved acceptances produce one revision.
- Accepting leaves the other outputs and results of the attempt in the project. Declining to accept changes nothing. Downloading an output and opening the workflow in ComfyUI belong to their own feature.
- A Main revision has a stable link that reopens the same view after rename, restart and reopen. It shows the revision, its evidence and its source result, and links back to that result.
- The result and revision views open inside the workspace layout that `docs/intent.md` describes: the project sidebar, the workspace and the conversation panel. Main appears in the sidebar with its revision. The result keeps its stable link. Viewing a result or a revision makes it the project's last location.
- An interrupted attempt cannot be accepted, because the engine never reported an end, and the reason is given in words.
- If the source changed, its workflow is unreadable or a write is unsafe, explain why and leave Main unchanged. Missing media affects only that image.
- Errors and logs carry diagnostics only.

## Acceptance criteria

1. Accepting a baseline publishes Main revision 1, and the revision reopens from a stable link with its workflow, evaluation version, evidence, source result and conversation position.
2. A completed baseline with a readable workflow remains selectable with failed or unverified checks or no score.
3. Recorded reasons and unavailable images stay visible at review and on the revision.
4. Retrying acceptance of the same result, including after a restart, returns the same revision. Two interleaved acceptances produce one revision.
5. Acceptance shows the workflow, evaluation version and evidence before it takes effect, and no operation other than the operator's acceptance advances Main, including every agent tool call.
6. Accepting never starts a render.
7. A failed acceptance leaves Main unchanged, explains the cause, and leaves the project usable. After it, acceptance can be retried.
8. Main's revision and the result both open inside the sidebar, workspace and conversation layout, and their stable links reopen the same view after rename, restart and reopen. Viewing either one makes it the project's last location, so the project root returns to it.
9. The accepted revision and its evidence remain available after the engine's working files are gone, and a missing artifact shows as unavailable.
10. Error messages and logs carry diagnostics only.

## Scope boundaries

- Excludes starting a branch. [Idle forks](../idle-fork/story.md) start from recorded attempts.
- Excludes revisions after the first, and integration, decline and revalidation.
- Excludes a persistent collection of selected images.

## Open questions

None for this feature. `docs/architecture.md` ("Storage and recovery") records how Main's revisions are stored in the project repository, and the sidebar shows Main as `Main · revision N` or `Main · empty`. The persistent image collection decision is open in the roadmap and does not block this feature.
