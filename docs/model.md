# Domain model

This document owns the meaning of Trellis's distinctive domain structures. Types and schemas own exact field shapes. The operational definitions below explain the meaning of recorded states and transitions. They do not confer authority to initiate an action.

## Project and experiment identity

A run thread follows an Optimus branch. An iteration identifies a recorded experiment within its run. Use its source revision and measured parent when explaining change. A measured baseline, an abandoned experiment and an independent standalone evaluation are distinct. A Studio attempt ID is optional context for browsing. The remaining proposal and attempt records describe operations performed by Studio.

### Measurement and search eligibility

For new Optimus records, `measured` means the experiment produced a finite value for the configured primary metric. Zero counts. A different metric alone cannot substitute for the primary one. Preserve the full set of recorded metrics even when the primary value is missing.

Optimus determines which results can supply an automatic starting point under its configured constraints. A measured result can be ineligible. A warning alone adds no constraint. Unknown eligibility never supplies an automatic parent. Operator selection is independent of that decision.

The measured parent identifies the exact revision used to build a candidate. The previous experiment in time can be a different revision. A repair or retry can create several execution attempts for one experiment. Those attempts are distinct from each other and from a Studio approval.

## Run config

These completeness rules apply to creating a Studio baseline proposal. They never gate opening an existing project, viewing a result or accepting a reviewed change.

A run config is the versioned Trellis proposal for one execution. Each attempt identifies the proposal version the operator approved for execution. The baseline run config is the first kind. Later kinds add an intended change to an existing workflow and use the same structure.

A run config states:

- **Workflow.** The exact runnable ComfyUI workflow in UI format, held as a file in the project repository. The workflow that runs is byte-for-byte the workflow of the approved version.
- **Reference bindings.** Each binding names a reference, its purpose, and the named input slot of the workflow that it feeds. An image input slot is a `LoadImage` or `LoadImageMask` node, named by its title or, when it has none, by its node type and node identifier. Two slots with the same name, a slot with no binding, and a binding to a slot the workflow lacks each make the run config incomplete. The workflow's outputs are its `SaveImage` nodes.
- **Intended change.** For a baseline, "baseline only": the starting workflow runs as written, with no optimization iterations.
- **Evaluation.** The score axes and element goals that comfy-opt evaluates, under an evaluation version identifier. A different set is a different evaluation version.
- **Budget.** The seeds and the number of outputs the execution will produce. Cost is disclosed as that number of renders, with no currency or time estimate.

### Version identity

Each saved edit and each agent revision commits the run config to the project repository, and the commit identifies the version. The identifier is stable across branch renames and reopening. A version that changes after it was displayed is a different version, and approval refers to one version only. A version is complete or incomplete, and only a complete version can be approved.

### Completeness

A version is complete when all of the following hold. Each missing piece is named to the operator.

- The workflow is structurally valid: links resolve, every node type is installed, and every output the evaluation scores exists.
- Every input slot that needs an image is bound to a reference that exists.
- Seeds and an output count of at least one are declared.
- At least one score axis exists, because comfy-opt requires one, and every check names what it measures once.

### Checks

A check has an identifier, a label, a kind and the name of what it measures. Studio sends each one to comfy-opt as part of the goal and keeps no pass or fail rule of its own.

- **Score axis.** A scored dimension of the output. It is sent as a goal axis. comfy-opt has no threshold for an axis, so Studio states none and reports no verdict for one.
- **Required element.** An element the engine must find. It is sent as a required element, and comfy-opt records a check for it.
- **Forbidden element.** An element the engine must not find. It is sent as a forbidden element, and comfy-opt records a check for it.
- **Optional element.** A preference. It is sent as an optional element, and comfy-opt records a detection for it and no check. A missed preference never becomes a failure.
- **Weight.** A Studio check carries none. The engine’s objective and metric weights remain distinct from per-check observations.

Free text from the operator or the agent is never turned into a check. Only the kinds above reach the engine.

## Result and evidence

A result identifies the run and experiment or standalone evaluation that produced it. Show the applicable workflow, evaluation version, outputs and conversation position wherever recorded. Missing Studio metadata does not invalidate an external experiment.

- **Output slot.** Each declared output has one slot with a stable identity within the attempt. A slot is present or missing. A missing slot is never omitted or renumbered. A present slot refers to a retained artifact that is available or unavailable.
- **Recorded checks.** Studio shows the checks, detections, metrics, reasons and missing evidence exactly as the engine recorded them. A check is passed, failed or unverified, and a detection is present, absent or not judged. These stay distinct: absent, not judged and failed are never merged, and a missing slot, missing evidence or unjudged evidence is never shown as passed. Studio computes no pass or fail result, no count of its own and no overall verdict from them. Placeholder scores stay visible, labeled as such.
- **Output outcomes.** A standalone render can complete with a valid image and no configured analyst. The image is unjudged. Neither rendering nor evaluation failed. Distinguish that case from a render failure, an evaluator failure with or without an image, and a low score on a valid output.
- **Warnings.** A failed or unverified recorded check, or an unavailable image, can be reported as a warning beside the evidence it concerns. A warning never prevents operator-directed acceptance.

## Attempts

An attempt is one execution of one run config version. It is running, complete or interrupted, and a complete or interrupted attempt is terminal.

- **Complete.** The engine reported an end. A run that ended without any usable output is complete, with every slot missing. It is not interrupted.
- **Interrupted.** The engine's process is gone and its report never became terminal or cannot be read. The attempt keeps the outputs a manifest records, which is none when the engine wrote no manifest, and shows every other slot as missing. An unfamiliar evaluator alone cannot establish interruption. A process that is still alive is never interrupted. Trellis never relaunches an interrupted attempt by itself.
- **Retry eligibility.** The latest attempt for a version meets the retry rule if it was interrupted or completed with no scored slot. The existing “failed” label for the latter case applies only to retry eligibility. It says nothing about why a score is absent. An unjudged image and an image retained after evaluator failure can both meet this rule.
- **Approve and Run again.** Approving a version returns its original attempt, whatever happened to it. Run again requires an eligible attempt and separate operator confirmation. It records a new attempt for the same version. The version's attempts form a chain, and each keeps its own result and retained images. A branch has at most one running attempt.
- **Conversation position.** An attempt records the position of the Integration thread when the action that created it was taken: the number of records in the thread's turn log, an empty thread, or unknown for an attempt recorded before positions existed. Approve records the position at approval, and Run again records its own, so each attempt of a version can come from a different point.

## Fork

A fork is an idle workspace opened from a recorded result. It holds the result's run config version, handles to the result's output slots, and a copy of the source thread's first N turn log records, where N is the position the result recorded. An empty position gives no records. An unknown position, and a recorded position larger than the source log now holds, also give no records, and the fork says which case applies, never reinterpreting the position. A fork divider record follows the copied records and names the origin, so the fork's own positions count its log including the copy and the divider. Messages sent in the parent after the fork point never enter the fork, and the fork's messages never enter the parent.
