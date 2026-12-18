# Approve the proposal, render the baseline, reopen the result

## Outcome

The operator approves the exact baseline proposal they are looking at. The engine runs it once, with no optimization loop, and the operator reopens the same result later, with its images, checks and evidence, from a stable link. A result's images and evidence can be trusted to come from the workflow they approved.

## Behavior

- A proposal that is complete shows an Approve and go action. Approving authorizes that displayed version and nothing else. A proposal that is incomplete, edited after it was shown or no longer current cannot be approved.
- Approval, or an explicitly confirmed Run again, is the only way a render starts. Chatting, drafting, editing, viewing and every agent action never submit one, and the agent has no way to approve or rerun.
- Approving the same proposal version twice, including a retry after a failure or a restart, returns the same attempt and never starts a second. A branch has at most one active attempt.
- Approval shows the cost as the number of renders it authorizes, with no currency or time estimate. Studio checks the supported output count, and an approval that declares more is refused with the reason before anything launches.
- The attempt records the proposal version it was approved against, the seeds and budget the approval declares, and which reference fed which input. The workflow that runs is exactly the approved one.
- The workspace shows progress while the attempt runs. The attempt survives a Trellis server restart. The execution can finish while Trellis is offline, and a restarted Trellis shows its progress or retained result without launching it again. A stale status report never leaves an attempt apparently running. When the execution's process is gone and its status never reached a terminal state, the attempt shows as interrupted, keeps any outputs the engine finished, and is never relaunched by Trellis on its own.
- **Run again** needs separate operator confirmation. It starts a new attempt for the same version when the latest attempt was interrupted or completed with no scored slot. Approve still returns the original.
- Every output the approval declared has a slot in the result. A missing output keeps its slot and is shown as missing. It is never omitted or renumbered.
- Display the recorded evaluation version, per-output observations, checks and reasons alongside any aggregate measures. Distinguish a reported absence from a missing observation.
- Render failure, an evaluation failure with an image, an evaluation failure without one, and a low score on a valid output are distinguishable in words.
- The result is retained in the project, with its images, before the execution target is released. An artifact that has gone missing shows as unavailable.
- A valid image without a configured analyst is unjudged. A failed evaluator can also leave an image. Show the recorded reason in either case.
- Record the conversation position for an idle fork from the result.
- Each result has a stable link that reopens the same view after rename, restart and reopen.
- Errors and logs carry operation identifiers and classified failures, and service credentials stay out of them.
- When the engine is unavailable or fails to start, the operator is told what failed and what still works, and the project stays usable.

## Acceptance criteria

1. Approving a complete proposal starts one baseline attempt. Its result opens from a stable link.
2. Retrying approval of the same version, including after a Trellis restart, returns the same attempt. Two interleaved approvals start one attempt.
3. Confirm Run again after interruption or completion without a scored slot. Verify a new attempt for that version. Refuse while running or when a slot was scored.
4. An incomplete, stale or edited-after-shown proposal cannot be approved, and the reason is given.
5. No operation other than the operator's approval or Run again starts a render, including every agent tool call.
6. Restarting Trellis during execution shows the same attempt, and on completion its retained result, without another launch. If the execution's process is gone, the attempt shows as interrupted and nothing relaunches.
7. An approval that declares more outputs than the engine supports is refused before launch, with the reason.
8. Missing slots keep their identities. Display recorded checks per output even when an aggregate score is present.
9. Each failure kind from the behavior list shows its own explanation.
10. The result's images and evidence remain available after the engine's working files are gone, and a missing artifact shows as unavailable.
11. A low score, failed check or missing judgment leaves results available for inspection and operator choice.
12. The result's recorded conversation position identifies the thread point it came from.
13. Error messages and logs carry diagnostics only, and no service credential appears in them.

## Scope boundaries

- Excludes accepting a result into Main, branching and forking, pause, resume and stop, and integration. The next features build on the recorded result.
- Excludes proposal drafting and the conversation. This feature consumes the versioned proposal from the proposal feature and does not define a second proposal format.
- Routine checks use a substitute engine for approval, retry, recorded evidence, partial and failed renders, restart and reopen. [Live verification](../live-baseline/story.md) is separate and requires operator authorization.
- Trellis translates the approved proposal into the sibling's input at one adapter boundary and does not change the sibling.
