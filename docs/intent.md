# Project intent

Trellis Studio is a local GUI over an Optimus project. One operator browses run branches as threads, inspects iterations and workflow changes, directs new experiments and chooses findings to bring into the accepted workflow. An existing project opens without a previous Studio session. The first release supports one open project, ComfyUI text-to-image and image-to-image workflows, and still images.

The operator decides what to try and what to keep. Optimus searches within the approved objective and budget. comfy-opt executes and measures through ComfyUI. Trellis presents their records and invokes tools on the operator’s behalf. Browsing, comparison and selection work with the Studio Agent disabled.

## Vocabulary

- **Project**: the Optimus Git target and associated artifacts. The operator can also start from a blank Studio workspace. Main identifies the accepted workflow. Existing projects need no Studio-created first revision.
- **Run config**: a versioned Trellis proposal describing the exact starting workflow, reference bindings, intended change, evaluation and budget. The baseline proposal includes the runnable graph and the score axes and element goals the engine evaluates.
- **Reference**: an image with a project-local identity and an operator-supplied free-text purpose. A binding names the reference that feeds a workflow input.
- **Branch**: an Optimus run branch displayed as a thread. A pending fork can have an origin and conversation before a new run exists.
- **Attempt**: a budgeted execution. An experiment recorded outside Trellis requires no reconstructed approval.
- **Iteration**: one workflow state tried during an attempt, with the evaluation in force, change description, outputs and evidence.
- **Evidence**: images, measured values, reported checks and provenance. Show failed and unverified checks and any missing evidence. Automatic search eligibility belongs to Optimus. The operator may select and keep an otherwise usable result regardless of score or eligibility.
- **Integration**: a new Optimus session adapts the operator’s selected workflow change to current Main. The source and destination remain identifiable. One integration is open at a time.

## Authority

Only the operator's explicit actions launch execution, pause, resume, stop, revalidate, accept or decline. Approving a proposal authorizes the displayed version; a changed proposal needs fresh approval. Retrying the same approval returns the same attempt, and retrying acceptance never advances Main twice. When an attempt is eligible for retry, **Run again** is a separate explicit action that records a new attempt for the same proposal version. Drafting, viewing, forking, reading, discussing and selecting a result never submit a render. A conversational recommendation never performs an authorized action.

Sending a message authorizes a reply. The Studio Agent asks brief clarifying questions and translates a request into a goal and a scoped tool action. The same approval, budget and safety rules apply through chat and direct controls. The agent neither picks a winner nor steers the optimizer. A changed objective or constraint needs operator approval. An iteration budget bounds the search without prescribing individual edits.

## Browse an existing project

Open the target without importing, checking out a branch or writing Studio metadata to it. An external project's history is passive and read-only, and needs no Studio marker. Follow a run branch, select a recorded iteration and inspect its actual workflow difference, outputs and measures. A missing file or unsupported evaluator leaves the rest of the result visible. The operator can compare earlier and later iterations independently of ranking or run status. The same link resolves after restart without chat or a Studio-created attempt.

Show what changed from the workflow the experiment actually used. Keep the order of experiments visible even when the search skipped a result as a starting point. Let the operator inspect each recorded measurement, the reason for any search restriction and any gaps in the evidence. Never hide or discard an experiment because of its outcome, a warning, an unknown value or the optimizer’s choice.

## From first render to Main

1. The operator describes the goal and supplies references or a starting workflow. A short exchange can clarify requirements and prepare the tool inputs.
2. The operator prepares a baseline run config directly or with the agent. The interface shows what will run, with graph and evaluation detail on demand, and the operator can edit the draft.
3. **Approve and go** validates that inputs and the execution target are usable, records the proposal commit against the launch, and starts execution.
4. Baseline execution renders and scores the approved workflow with zero optimization iterations. Its budget covers the declared outputs or replicas. The result shows images and the checks, detections and metrics the engine recorded. A render failure or incomplete evaluation remains inspectable.
5. **Accept baseline as Main** establishes revision 1 in a new project when the operator chooses it. Show failed or unverified checks and missing evidence as the engine recorded them. The operator may instead branch or download an output.

## Branches and conversations

- **Branch from here** opens a branch workspace from a Main revision or a recorded branch result. It inherits the exact workflow, evaluation, output references and conversation through the selected point, shows one linked origin and a fork divider, and starts idle. New instructions modify the inherited state.
- A Studio conversation records a durable position for each branchable result it accompanies. An external result may have no conversation. Messages sent after the fork point stay in the parent.
- A message's subject is captured when it is sent; later selection changes never alter what "this one" meant.
- The agent can use permitted evidence to clarify a request and identify the intended source. It cites the source when bringing information across threads.
- Every result link resolves to the same result across branch renames, multiple attempts and project reopens. Optimus experiment numbers are scoped to a run, so two attempts that each produced an iteration numbered one remain distinguishable.
- Each result stays attributable to its attempt and branch. A completed or stopped attempt can be followed by a newly approved attempt from a selected result.

## Execution and control

Branches, including an integration, can have work in flight independently. Each branch has at most one active attempt, including while paused. Draft changes begin on a new fork or after the attempt closes. Simultaneous attempts cannot alter each other's checkout, history, artifacts or cancellation. ComfyUI owns render scheduling, so a shared GPU may serialize renders while the operator inspects or discusses any branch.

- **Pause** finishes the current iteration and prevents the next from starting. The interface shows Pausing until the boundary is reached, and offers Pause only when further work remains to hold.
- **Resume** continues the same approved attempt with its remaining budget and history.
- **Stop** discards the attempt's pending work and requests termination of its active work as soon as supported. The interface shows Stopping until the outcome is known. Completed results and other attempts are preserved.
- **Stop reply** interrupts only the streaming agent response in that thread.

Closing the browser or restarting the Trellis server leaves the same attempt running. On return, the studio shows that it is running or the outcome it reached while Trellis was offline. If execution is interrupted or its owner is lost, completed work is reconciled and the interruption identified before further execution is allowed. A stale status report never leaves an attempt apparently running indefinitely. Recovery preserves user changes and never terminates unrelated processes or another branch's render.

## Integration and acceptance

1. **Use in Integration** creates a draft from the current accepted revision. The interface shows both the Main revision and the source result, for example "Starting from Main · revision 4" and "Using Rain on glass · iteration 2." The source supplies workflow differences and evaluation evidence, and Main may have advanced substantially since the source forked. Any exploration, including a deeply nested one, can supply a finding, and the operator can incorporate several findings in sequence.
2. Show the selected mechanism, current Main workflow, evaluation goals and budget. **Approve and go** starts a new Optimus session from that Main revision to adapt the mechanism and iterate. This is required for every Integration, even when the edit looks simple. The source is evidence only. Never merge, cherry-pick or patch its changes directly onto Main. Surface conflicts for the operator to resolve.
3. Show every candidate and its available evidence, including failed checks and missing outputs. The operator can select an earlier iteration even when automatic search preferred another.
4. Re-scoring under a changed evaluation is optional. Preserve original evidence and obtain authorization for any additional work.
5. Review the selected Integration iteration’s workflow diff against the starting Main revision and its evaluation evidence. **Accept iteration N into Main** publishes that iteration as one new revision only after explicit confirmation. Link both the Integration result and the source exploration. Exclude edits from later iterations. Refuse unsafe or stale writes and require fresh review and confirmation if the base or evidence changed. Scores and checks inform the operator’s decision.
6. **Decline** closes the integration and leaves Main unchanged. The attempt, results, discussion and source links stay inspectable and branchable. Acceptance likewise preserves unselected results.

## Evidence and storage

Git and Optimus supply branch and experiment history. Producer records locate media and measurements. Trellis retains only what its own operations need, such as drafts, conversations, selection, explicit approvals and recovery information. A cache can be discarded without losing the ability to browse existing history. Existing Studio records remain readable.

Before an execution target is released, its referenced commits, artifacts and evidence are retained in the project. A missing artifact has a visible unavailable state. The operator can download an individual output, inspect its origin, and export or open a selected workflow in ComfyUI independently of Main acceptance.

## Studio Agent

The agent responds to user messages. Experiment events update the workspace directly. Each active thread streams independently. The agent can inspect the project content needed for the conversation, including the original workflow, reference images and their purposes, results and errors. The operator and evaluator supply visual judgments.

Deploy the Studio Agent with a model trusted with the project’s contents.

## Workspace

The studio targets a laptop layout, with a reference viewport of 1440 × 900: a collapsible project sidebar (232 px), a central result workspace and a collapsible conversation (360 px). The Round 2 boards illustrate this layout. Product requirements take precedence over examples.

- Integration opens on accepted Main with its revision strip, preserved checks and any pending review. The sidebar lists explorations, fork origins and concise status, and selecting a branch opens its thread. A removable composer chip identifies the result under discussion.
- The iteration strip and controls are grouped by run. The focused result shows what changed, images and outcome first. Selecting a thumbnail opens the iteration gallery. Scores, evaluator observations, workflow diff and provenance open on demand. Two results can be compared across branches or against Main, with score deltas only where the underlying measures are comparable.
- The same identifiable input or output slot keeps its place across strip tiles, and a missing slot stays visibly missing. Where stable identity is unavailable, the image is labelled a representative preview.
- Evidence appears incrementally: work started, outputs arriving, score pending, low score on a valid output, evaluator error with an image, execution error without one. Status is legible in words as well as color. Budget exhaustion is neutral when a result exists.
- New activity never moves the reader's selection, scroll position or message subject. Stable URLs reopen a result, and the project root restores the last location. Incorporated source results are marked, and each accepted revision links back to its evidence.

## Boundaries and open decisions

- An upstream gap does not change Studio semantics or give Trellis authority to decide for the operator.
- Only the operator can authorize a render, including when a proposal originated in chat.
- Unresolved: whether a persistent collection of selected images is needed.
