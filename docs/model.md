# Domain model

This document owns the meaning of Trellis's distinctive domain structures. Types and schemas own exact field shapes. Product behavior and authority rules live elsewhere.

## Run config

A run config is the versioned Trellis proposal for one execution. It is the only thing an operator approves, and every attempt starts from one of its versions. The baseline run config is the first kind. Later kinds add an intended change to an existing workflow and use the same structure.

A run config states:

- **Workflow.** The exact runnable ComfyUI workflow in UI format, held as a file in the project repository. The workflow that runs is byte-for-byte the workflow of the approved version.
- **Reference bindings.** Each binding names a reference, its purpose, and the named input slot of the workflow that it feeds. An image input slot is a `LoadImage` or `LoadImageMask` node, named by its title or, when it has none, by its node type and node identifier. Two slots with the same name, a slot with no binding, and a binding to a slot the workflow lacks each make the run config incomplete. The workflow's outputs are its `SaveImage` nodes.
- **Intended change.** For a baseline, "baseline only": the starting workflow runs as written, with no optimization iterations.
- **Evaluation.** The checks and targets that score the outputs, under an evaluation version identifier. A different set of checks is a different evaluation version.
- **Budget.** The seeds and the number of outputs the execution will produce. Cost is disclosed as that number of renders, with no currency or time estimate.
- **Constraints.** Limits the execution must respect, stated by the operator or carried from Main.

### Version identity

Each saved edit and each agent revision commits the run config to the project repository, and the commit identifies the version. The identifier is stable across branch renames and reopening. A version that changes after it was displayed is a different version, and approval refers to one version only. A version is complete or incomplete, and only a complete version can be approved.

### Completeness

A version is complete when all of the following hold. Each missing piece is named to the operator.

- The workflow is structurally valid: links resolve, every node type is installed, and every output the evaluation scores exists.
- Every input slot that needs an image is bound to a reference that exists.
- Seeds and an output count of at least one are declared.
- At least one required check exists, and every required check is fully specified.
- Every declared output is scored by at least one check.

### Checks

A check has an identifier, a label, a kind and a scope.

- **Kind.** A required check must hold for a result to qualify. An optional target is a preference. Missing it never disqualifies a result and stays visible.
- **Measure.** What the check observes, expressed in the evaluation engine's terms. Trellis applies the threshold. The engine reports scores and detections, and a pass or fail verdict comes from Trellis alone.
- **Scope.** Per output means each output is judged alone. Aggregate means the set of outputs is judged together, for example by a median. An aggregate never satisfies a per-output check.
- **Threshold.** The score or detection state at which the check holds, including its direction. An element the output must not contain is a required check whose threshold holds when the detection is absent.
- **Weight.** A check carries none. Qualification judges each check against its own threshold and forms no composite score. Translating checks into an engine's weighted axes is the adapter's concern, and any later need for a primary metric adds weights then.
- **Evidence.** The kind of observation that satisfies the check, such as a per-axis score or a detection with a reference to its location in the output. A check with no evidence of that kind is unverified.

## Result and qualification

A result belongs to one attempt and records the run config version it ran, the evaluation version that scored it, and the conversation position it came from, which is the tip of the thread when the operator approved.

- **Output slot.** Each declared output has one slot with a stable identity within the attempt. A slot is present or missing. A missing slot is never omitted or renumbered. A present slot refers to a retained artifact that is available or unavailable.
- **Check result.** For each check, and for each output slot a per-output check covers, the result is passed, failed or unverified. A missing slot, missing evidence, an evaluation that failed before reaching the output, unjudged evidence (an image the evaluator did not judge), unfamiliar evidence (a kind of evaluator Trellis has no reading for), or evidence the engine labels as coming from a placeholder scorer makes that check unverified, never failed and never passed. A low score or a failed check stays visible as such. Placeholder scores stay visible, labeled as such.
- **Failure kinds.** A result distinguishes render failure, evaluation failure with an image, evaluation failure without one, and a low score on a valid output.
- **Qualifies.** A result qualifies when every required check holds for every output slot it covers, and every slot those checks cover is present. Otherwise it does not, and the reason names the check, the slot and whether the cause is a failure or missing evidence. A missed optional target does not change the verdict. With no required check, nothing can fail, so a result qualifies vacuously. Completeness keeps such a run config from being approved.

## Attempts

An attempt is one execution of one run config version. It is running, complete or interrupted, and a complete or interrupted attempt is terminal.

- **Complete.** The engine reported an end. A run that ended without any usable output is complete, with every slot missing. It is not interrupted.
- **Interrupted.** The engine's process is gone and its report never became terminal or cannot be read. The attempt keeps the outputs a manifest records, which is none when the engine wrote no manifest, shows every other slot as missing, and qualifies from that evidence alone, so a check that needs a missing slot or an aggregate stays unverified. A process that is still alive is never interrupted. Trellis never relaunches an interrupted attempt by itself.
- **Failed.** A complete attempt with no scored slot is failed, including one whose outputs all failed evaluation and kept their images. An interrupted attempt is eligible to run again.
- **Approve and Run again.** Approving a version returns its original attempt, whatever happened to it. Run again is a separate explicit operator action. It is allowed only when the latest attempt of the version is failed or interrupted, and it records a new attempt for the same version. The version's attempts form a chain, and each keeps its own result and retained images. A branch has at most one running attempt.
- **Conversation position.** An attempt records the position of the Integration thread when the action that created it was taken: the number of records in the thread's turn log, an empty thread, or unknown for an attempt recorded before positions existed. Approve records the position at approval, and Run again records its own, so each attempt of a version can come from a different point.

## Fork

A fork is an idle workspace opened from a recorded result. It holds the result's run config version, handles to the result's output slots, and a copy of the source thread's first N turn log records, where N is the position the result recorded. An empty position gives no records. An unknown position, and a recorded position larger than the source log now holds, also give no records, and the fork says which case applies, never reinterpreting the position. A fork divider record follows the copied records and names the origin, so the fork's own positions count its log including the copy and the divider. Messages sent in the parent after the fork point never enter the fork, and the fork's messages never enter the parent.
