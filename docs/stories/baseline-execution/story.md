# Approve the proposal, render and score the baseline, reopen the result

> **Historical scope.** Qualification in this story describes the check verdict. It does not determine eligibility for Main.

## Outcome

The operator approves the exact baseline proposal they are looking at. Trellis renders and scores it once, with no optimization loop, and the operator reopens the same result later, with its images, checks and evidence, from a stable link. A result's images and evidence can be trusted to come from the workflow they approved.

## Behavior

- A proposal that is complete shows an Approve and go action. Approving authorizes that displayed version and nothing else. A proposal that is incomplete, edited after it was shown or no longer current cannot be approved.
- Approval, or Run again on a failed attempt, is the only way a render starts. Chatting, drafting, editing, viewing and every agent action never submit one, and the agent has no way to approve or rerun.
- Approving the same proposal version twice, including a retry after a failure or a restart, returns the same attempt and never starts a second. A branch has at most one active attempt.
- Approval shows the cost as the number of renders it authorizes, with no currency or time estimate. The engine reports how many outputs it supports, and an approval that declares more is refused with the reason before anything launches.
- The attempt records the proposal version it was approved against, the seeds and budget the approval declares, and which reference fed which input. The workflow that runs is exactly the approved one.
- The workspace shows progress while the attempt runs. The attempt survives a Trellis server restart. The execution can finish while Trellis is offline, and a restarted Trellis shows its progress or retained result without launching it again. A stale status report never leaves an attempt apparently running. When the execution's process is gone and its status never reached a terminal state, the attempt shows as interrupted, keeps any outputs the engine finished, and is never relaunched by Trellis on its own.
- After a failed or interrupted attempt, the operator can choose **Run again**. It is a separate explicit action, allowed only when the previous attempt is terminal and failed or interrupted, and it records a new attempt for the same proposal version. Approve itself still returns the original attempt.
- Every output the approval declared has a slot in the result. A missing output keeps its slot and is shown as missing. It is never omitted or renumbered.
- Each output carries its scores and check results, and the result carries the aggregates and the evaluation version that produced them. A check passes, fails or is unverified. A check with no evidence is unverified and never passes. A median alone never shows that every output met a per-output requirement.
- Render failure, an evaluation failure with an image, an evaluation failure without one, and a low score on a valid output are distinguishable in words.
- The result is retained in the project, with its images, before the execution target is released. An artifact that has gone missing shows as unavailable.
- Qualification applies the approved checks to the evidence: required checks must pass for every output they cover, and a missed optional target stays visible without disqualifying the result. A result is shown as qualifying or not, with the reason.
- The result records the conversation position it came from, so a later feature can branch from it, including from a baseline that does not qualify.
- Each result has a stable link that reopens the same view after rename, restart and reopen.
- Results, errors and logs follow the trusted-content boundary. Until the sibling engine ships its redaction feature, live runs use only non-confidential content and the engine's evidence is numeric only.
- When the engine is unavailable or fails to start, the operator is told what failed and what still works, and the project stays usable.

## Acceptance criteria

1. Approving a complete proposal starts one attempt, which renders and scores the baseline, and its result opens from a stable link.
2. Retrying approval of the same version, including after a Trellis restart, returns the same attempt. Two interleaved approvals start one attempt.
3. Run again on a failed or interrupted attempt records a new attempt for the same version. It is refused while the previous attempt is running or finished successfully.
4. An incomplete, stale or edited-after-shown proposal cannot be approved, and the reason is given.
5. No operation other than the operator's approval or Run again starts a render, including every agent tool call.
6. Restarting Trellis during execution shows the same attempt, and on completion its retained result, without another launch. If the execution's process is gone, the attempt shows as interrupted and nothing relaunches.
7. An approval that declares more outputs than the engine supports is refused before launch, with the reason.
8. A batch with a missing output keeps the slot as missing, and a check with no evidence shows as unverified. An aggregate that passes does not hide a single output that fails.
9. Each failure kind from the behavior list shows its own explanation.
10. The result's images and evidence remain available after the engine's working files are gone, and a missing artifact shows as unavailable.
11. A missed optional target does not stop a result from qualifying and stays visible. A missed required check does.
12. The result's recorded conversation position identifies the thread point it came from.
13. A distinctive trusted value appears in no result, error message or log.

## Scope boundaries

- Excludes accepting a result into Main, branching and forking, pause, resume and stop, and integration. The next features build on the recorded result.
- Excludes proposal drafting, the conversation and trusted entry. This feature consumes the versioned proposal from the proposal feature and does not define a second proposal format.
- The test-backed studio flow uses a substitute at the sibling engine boundary and covers approval, retry, qualification, partial and failed renders, restart and reopen. The live demonstration runs the real engine and ComfyUI once the sibling capability exists and only on the operator's explicit authorization for each real run. The two claims are tracked separately.
- Trellis translates the approved proposal into the sibling's input at one adapter boundary and does not change the sibling.

## Open questions

- The exact shape of the sibling engine's per-output manifest and status file is designed but not built, and may change before its first release. Intake states the assumption it designs against and keeps the uncertainty at the adapter.
