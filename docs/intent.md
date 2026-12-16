# Project intent

Trellis Studio is a local web application for one person developing an image-generation workflow. The operator starts with an intention and reference images, approves a first render, explores several directions, and incorporates a finding into the accepted workflow. The first release supports one open project, ComfyUI text-to-image and image-to-image workflows, and still-image results. Video is a later extension.

The operator gives direction and holds the authority to run workflow execution and evaluation and to change accepted work. Sending a chat message authorizes the Studio Agent's reply and needs no further approval; **Approve and go** authorizes the displayed workflow and budget. A conversational Studio Agent drafts and explains. Optimus chooses which workflow edits to try within an approved budget. comfy-opt executes and evaluates workflows, and ComfyUI renders them.

## Vocabulary

- **Project**: the local Git repository for a workflow, with its working files, an Integration conversation, and an accepted line called **Main**. Before the first acceptance Main has zero revisions. An empty or partly drafted project can be closed and reopened.
- **Run config**: a versioned Trellis proposal describing the exact starting workflow, reference bindings, intended change, evaluation, constraints and budget. The baseline proposal includes the runnable graph and how its outputs are scored.
- **Reference**: an image with a project-local identity, an operator-supplied free-text purpose, and a role from a fixed list: subject, structure, pose, palette, style, texture or other. A reference attached before roles existed is unassigned until the operator gives it one. The Studio Agent sees the role, never the purpose, and the role is not part of any run config.
- **Branch**: a named line of exploration with its own conversation thread and a sequence of budgeted attempts.
- **Attempt**: one approved, budgeted execution on a branch, starting at an identified workflow commit.
- **Iteration**: one workflow state tried during an attempt, with the evaluation in force, change description, outputs and evidence.
- **Qualification**: the verdict that a result meets the versioned evaluation's required checks. A workflow may produce several outputs, partial results or none, and qualification works from whatever outputs exist. A required check states what it measures, whether it applies per output or to an aggregate, and what evidence satisfies it. A mandatory check with missing evidence stays unverified. Optional targets express preferences and can be missed without disqualifying a result. An aggregate such as a median cannot establish that every output passed a per-output check.
- **Integration**: an Optimus attempt to adapt a finding onto current Main. One integration is open at a time, from creation until acceptance or decline.

## Authority

Only the operator's explicit actions launch execution, pause, resume, stop, revalidate, accept or decline. Approving a proposal authorizes the displayed version; a changed proposal needs fresh approval. Retrying the same approval returns the same attempt, and retrying acceptance never advances Main twice. After a failed or interrupted attempt, **Run again** is a separate explicit action that records a new attempt for the same proposal version. Drafting, viewing, forking, reading, discussing and selecting a result never submit a render. A conversational recommendation never performs an authorized action.

The agent can read project evidence and propose versioned run configs. A finding becomes a constraint only through an explicit proposal and operator approval. The user gives direction; a budget of four iterations authorizes bounded exploration and promises no particular four edits.

## From first render to Main

1. In the Integration conversation the operator describes the goal and supplies references or an existing workflow. The agent asks questions, inspects installed resources, and drafts or adapts a graph. Workflow complexity follows the goal and available capabilities.
2. The agent proposes a baseline run config. The interface shows what will run, with graph and evaluation detail on demand, and the operator can edit the draft.
3. **Approve and go** validates that inputs and the execution target are usable, records the proposal commit against the launch, and starts execution.
4. Baseline execution renders and scores the approved workflow with zero optimization iterations. Its budget covers the declared outputs or replicas. The result shows images, required checks, targets and available evidence. A render failure or incomplete evaluation remains inspectable.
5. **Accept baseline as Main** establishes revision 1 from the selected qualifying baseline. A missed optional target stays visible at acceptance. The operator can instead branch from the baseline or download an output without advancing Main.

## Branches and conversations

- **Branch from here** opens a branch workspace from a Main revision or a recorded branch result. It inherits the exact workflow, evaluation, output references and conversation through the selected point, shows one linked origin and a fork divider, and starts idle. New instructions modify the inherited state.
- Each branchable result, including Main revisions, captures a durable conversation position. Messages sent in the parent after the fork point stay in the parent.
- A message's subject is captured when it is sent; later selection changes never alter what "this one" meant.
- The agent can consult eligible evidence from anywhere in the project, including work completed after a fork, and cites the source when it brings a later finding into another conversation.
- Every result link resolves to the same result across branch renames, multiple attempts and project reopens. Optimus experiment numbers are scoped to a run, so two attempts that each produced an iteration numbered one remain distinguishable.
- Each result stays attributable to its attempt and branch. A completed or stopped attempt can be followed by a newly approved attempt from a selected result.

## Execution and control

Branches, including an integration, can have work in flight independently. Each branch has at most one active attempt, including while paused. Draft changes begin on a new fork or after the attempt closes. Simultaneous attempts cannot alter each other's checkout, history, artifacts or cancellation. ComfyUI owns render scheduling, so a shared GPU may serialize renders while the operator inspects or discusses any branch.

- **Pause** finishes the current iteration and prevents the next from starting. The interface shows Pausing until the boundary is reached, and offers Pause only when further work remains to hold.
- **Resume** continues the same approved attempt with its remaining budget and history.
- **Stop** discards the attempt's pending work and requests termination of its active work as soon as supported. The interface shows Stopping until the outcome is known. Completed results and other attempts are preserved.
- **Stop reply** interrupts only the streaming agent response in that thread.

Closing the browser or restarting the Trellis server leaves the same attempt running. On return, the studio shows its current progress or the outcome it reached while Trellis was offline. If execution is interrupted or its owner is lost, completed work is reconciled and the interruption identified before further execution is allowed. A stale status report never leaves an attempt apparently running indefinitely. Recovery preserves user changes and never terminates unrelated processes or another branch's render.

## Integration and acceptance

1. **Use in Integration** creates a draft from the current accepted revision. The interface shows both the Main revision and the source result, for example "Starting from Main · revision 4" and "Using Rain on glass · iteration 2." The source supplies workflow differences and evaluation evidence, and Main may have advanced substantially since the source forked. Any exploration, including a deeply nested one, can contribute directly, and the operator can incorporate several findings in sequence.
2. The proposal identifies the incoming mechanism, the criteria the attempt must demonstrate, Main's checks to preserve, and which incoming checks to carry forward. A previously approved exception may be applied with a citation. Unresolved conflicts surface through the Integration thread, and separate workflow modes need explicit user direction.
3. Review uses the same iteration cards and controls as exploration. A failed check appears beside its affected output. Reaching a budget limit, an execution error and a creative tradeoff are distinct outcomes. Any qualifying iteration can be selected, including one earlier than the tip.
4. The operator may explicitly revise criteria or authorize a new exception in a versioned draft. **Revalidate** scores the retained outputs under the revised evaluation and links the new evidence to them, preserving earlier evidence. When an output is absent or a check needs new renders, the interface explains what is missing and seeks a new execution approval.
5. **Accept iteration N into Main** shows the proposed workflow and policy changes, then publishes one new Main revision from the selected workflow commit, the approved evaluation version and qualifying evidence against the identified Main base. Provenance links to both the integration result and the source exploration. Later iteration edits never enter through selection of an earlier result. If the base or evidence changed after review, validation and approval refresh.
6. **Decline** closes the integration and leaves Main unchanged. The attempt, results, discussion and source links stay inspectable and branchable. Acceptance likewise preserves unselected results.

## Evidence and storage

The complete local repository is the unit of recovery. Its committed files hold workflow definitions, run configs and evaluations. Its Git branches, commits and ancestry record experiment history and accepted revisions. Files in the repository’s working directory hold the remaining project state, including generated outputs, reference media, conversations, fork positions, execution evidence and the last workspace location. Preserving the full project includes its uncommitted files. Caches are rebuildable. No separate database service is required.

Before an execution target is released, its referenced commits, artifacts and evidence are retained in the project. A missing artifact has a visible unavailable state. The operator can download an individual output, inspect its origin, and export or open a selected workflow in ComfyUI independently of Main acceptance.

## Studio Agent and trust

The agent responds to user messages; experiment events update the workspace directly. Each active thread streams independently. The agent receives textual evidence, and visual judgments come from the evaluator or operator.

comfy-opt's trusted-content boundary holds across agent tools, chat, session persistence, errors and logs. Frontier-tier tools receive permitted handles, workflow representations and scrubbed observations. Resolved trusted values and media stay with the local operator or a designated trusted tier. Users have a local path for entering trusted material that keeps it out of outgoing chat and general conversation history.

## Workspace

The studio targets a laptop layout, with a reference viewport of 1440 × 900: a collapsible project sidebar (232 px), a central result workspace and a collapsible conversation (360 px). The Round 2 boards in `docs/design/mockups/` are the visual reference, and this document governs where an illustrative board differs.

- Integration opens on accepted Main with its revision strip, preserved checks and any pending review. The sidebar lists explorations, fork origins and concise status, and selecting a branch opens its thread. A removable composer chip identifies the result under discussion.
- The iteration strip and controls are grouped by attempt. The focused result shows what changed, images and outcome first. Selecting a thumbnail opens the iteration gallery. Scores, evaluator observations, workflow diff and provenance open on demand. Two results can be compared across branches or against Main, with score deltas only where the underlying measures are comparable.
- The same identifiable input or output slot keeps its place across strip tiles, and a missing slot stays visibly missing. Where stable identity is unavailable, the image is labelled a representative preview.
- Evidence appears incrementally: work started, outputs arriving, score pending, low score on a valid output, evaluator error with an image, execution error without one. Status is legible in words as well as color. Budget exhaustion is neutral when a qualifying result exists.
- New activity never moves the reader's selection, scroll position or message subject. Stable URLs reopen a result, and the project root restores the last location. Incorporated source results are marked, and each accepted revision links back to its evidence.

## Boundaries and open decisions

- The first release is one open project, ComfyUI text-to-image and image-to-image, still images, with Optimus and comfy-opt as the optimization and evaluation engines. Their gaps are recorded as sibling requests, not worked around inside Trellis semantics.
- Simulated generation belongs in routine tests. Development runs against a real render or a paid endpoint follow the validation boundaries in `docs/agents/workflow.md`. In the studio, only the operator's explicit approval starts a render.
- Unresolved: whether a persistent collection of selected images is needed. Individual image download is in scope.
