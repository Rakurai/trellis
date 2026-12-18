# Project intent

Trellis Studio is a local GUI for one operator to create, reuse and improve workflows in an Optimus project. The MVP2 target covers one open project, ComfyUI text-to-image and image-to-image workflows, and still images.

The operator chooses a change directly or through a brief conversation. In a bounded search, the Optimus planner chooses each change before editing. **Every operation available to the autonomous optimization driver must be independently usable by a human-directed client under the same domain constraints and authorization boundaries.** Trellis conveys decisions, shows actual changes and preserves access to every result. Optimus owns project history and publishes Main. Its platform plugin supplies workflow expertise.

## Start and reuse a workflow

1. Open a project or create an empty one. Describe the desired workflow, import a UI workflow or use direct controls. Prepare and inspect the actual candidate, including its named inputs and adjustable controls, before supplying images. A draft can have unbound slots. Clarify ambiguous requests such as clearing an image versus removing the slot.
2. Review the change, the starting version, what stays fixed, input bindings and purposes, seed policy, outputs, cost limits and any requested measurements. Show what is missing. Creating, editing and rendering a directed workflow require no search objective, analyst, score or lesson.
3. **Approve and go** authorizes a first standalone execution with zero optimization iterations. Main remains empty until **Accept baseline as Main** publishes the chosen successful result as revision 1. Earlier results remain available after edits.
4. On established Main, **Apply and run** authorizes one displayed change and its execution. Success advances Main once if the reviewed base and candidate still match. **Run again** deliberately requests another execution with the displayed inputs and seed policy under the same publication rule. Identical workflow content and identical settings still produce a distinct iteration.
5. Inspect a result or request additional measurements on retained outputs without rerendering. Keep the original evidence and append each assessment with its criteria. A missing score or failed check cannot disqualify a successful render from operator use.

## Authority and recovery

Only the operator can authorize execution, publication, pause, resume, stop, revalidation or decline. Chat authorizes a reply. The Studio Agent clarifies the subject and translates guidance into a scoped request. Direct controls and conversation lead to the same review. Disclose any separately authorized editor work before invoking it. Drafting, reading, selecting, discussing and forking never submit a render.

Bind approval to the actual candidate, basis, inputs, settings, scope and limits. A changed proposal or repair that changes a human-approved candidate needs fresh review. An approved search may choose successive edits and repairs only within its bounds. Reconnecting or repeating a request recovers the same operation. A deliberate new execution needs a new authorization.

Keep failed and interrupted work visible with available outputs and reasons. Show uncertainty while the outcome is unknown. Preserve the last usable Main on failure. If Main moves, show the reviewed and current bases, retain any result and require a fresh proposal against current Main. Never silently resubmit or overwrite intervening work.

## Browse an existing project

Open the target without importing, checking out a branch or writing Studio metadata to it. An external project's history is passive and read-only, and needs no Studio marker. Follow a run branch, select a recorded iteration and inspect its actual workflow difference, outputs and measures. A missing file or unsupported evaluator leaves the rest of the result visible. The operator can compare earlier and later iterations independently of ranking or run status. The same link resolves after restart without chat or a Studio-created attempt.

Show what changed from the workflow the experiment actually used. Keep the order of experiments visible even when the search skipped a result as a starting point. Let the operator inspect each recorded measurement, the reason for any search restriction and any gaps in the evidence. Never hide or discard an experiment because of its outcome, a warning, an unknown value or the optimizer’s choice.

## Branches and conversations

- **Branch from here** opens a branch workspace from a Main revision or recorded iteration. It inherits the exact workflow, evaluation, output references and conversation through the selected point, shows one linked origin and a fork divider, and starts idle. New instructions modify the inherited state.
- **Approve exploration** authorizes a bounded search after review of the exact starting version, goal, reference bindings, policy, editable scope, requested measurements and budget. Disclose any additional baseline execution and distinguish iterations, replicas and repair limits. An exploration never advances Main.
- A Studio conversation records a durable position for each branchable result it accompanies. An external result may have no conversation. Messages sent after the fork point stay in the parent.
- A message's subject is captured when it is sent. Later selection changes never alter what "this one" meant.
- The agent can use permitted evidence to clarify a request and identify the intended source. It cites the source when bringing information across threads.
- Every result link resolves to the same result across branch renames, multiple attempts and project reopens. Optimus experiment numbers are scoped to a run, so two attempts that each produced an iteration numbered one remain distinguishable.
- Keep any associated attempt and branch identifiable on each result. A completed or stopped attempt can be followed by a newly approved attempt from a selected result.

## Execution and control

Branches, including an integration, can have work in flight independently. Each branch has at most one active attempt, including while paused. Draft changes begin on a new fork or after the attempt closes. Simultaneous attempts cannot alter each other's checkout, history, artifacts or cancellation. ComfyUI owns render scheduling, so a shared GPU may serialize renders while the operator inspects or discusses any branch.

- **Pause** finishes the current iteration and prevents the next from starting. The interface shows Pausing until the boundary is reached, and offers Pause only when further work remains to hold.
- **Resume** continues the same approved attempt with its remaining budget and history.
- **Stop** discards the attempt's pending work and requests termination of its active work as soon as supported. The interface shows Stopping until the outcome is known. Completed results and other attempts are preserved.
- **Stop reply** interrupts only the streaming agent response in that thread.

Closing the browser or restarting the Trellis server leaves the same attempt running. On return, the studio shows that it is running or the outcome it reached while Trellis was offline. If execution is interrupted or its owner is lost, completed work is reconciled and the interruption identified before further execution is allowed. A stale status report never leaves an attempt apparently running indefinitely. Recovery preserves user changes and never terminates unrelated processes or another branch's render.

## Integration and acceptance

1. **Use in Integration** creates a draft from the current accepted revision. Keep at most one Integration open. The interface shows both the Main revision and the source result, for example "Starting from Main · revision 4" and "Using Rain on glass · iteration 2." The source supplies workflow differences and evaluation evidence, and Main may have advanced substantially since the source forked. Any exploration, including a deeply nested one, can supply a finding, and the operator can incorporate several findings in sequence.
2. Show the selected mechanism, current Main workflow, evaluation goals and budget. **Approve adaptation** starts a new Optimus session from that Main revision to adapt the mechanism and iterate. This is required for every Integration, even when the edit looks simple. The source is evidence only. Never merge, cherry-pick or patch its changes directly onto Main. Surface conflicts for the operator to resolve.
3. Show every candidate and its available evidence, including failed checks and missing outputs. The operator can select an earlier iteration even when automatic search preferred another.
4. Re-scoring under a changed evaluation is optional. Preserve original evidence and obtain authorization for any additional work.
5. Review the selected Integration iteration’s workflow diff against the starting Main revision and its evaluation evidence. **Accept iteration N into Main** publishes that iteration as one new revision only after explicit confirmation. Link both the Integration result and the source exploration. Exclude edits from later iterations. Refuse unsafe or stale writes and require fresh review and confirmation if the base or evidence changed. Scores and checks inform the operator’s decision.
6. **Decline** closes the integration and leaves Main unchanged. The attempt, results, discussion and source links stay inspectable and branchable. Acceptance likewise preserves unselected results.

## Evidence and storage

Optimus supplies project and iteration history. Producer records locate media and measurements. Trellis retains only what its own operations need, such as drafts, conversations, selection, explicit approvals and recovery information. A cache can be discarded without losing the ability to browse existing history.

Before an execution target is released, its referenced commits, artifacts and evidence are retained in the project. A missing artifact has a visible unavailable state. The operator can inspect a selected workflow, export or open it in ComfyUI, and download an original output with its metadata independently of Main acceptance. None of these actions renders an image.

## Studio Agent

The agent responds to user messages. Experiment events update the workspace directly. Each active thread streams independently. The agent can inspect the project content needed for the conversation, including the original workflow, reference images and their purposes, results and errors. The operator and evaluator supply visual judgments.

Deploy the Studio Agent with a model trusted with the project’s contents.

## Workspace

The studio targets a laptop layout, with a reference viewport of 1440 × 900: a collapsible project sidebar (232 px), a central result workspace and a collapsible conversation (360 px). The Round 2 boards illustrate this layout. Product requirements take precedence over examples.

- Main shows its revisions. Integration shows the source and any pending review. The sidebar lists explorations, fork origins and concise status, and selecting a branch opens its thread. A removable composer chip identifies the result under discussion.
- The iteration strip and controls group results by run when applicable. The focused result shows what changed, images and outcome first. Selecting a thumbnail opens the iteration gallery. Scores, evaluator observations, workflow diff and provenance open on demand. Two results can be compared across branches or against Main, with score deltas only where the underlying measures are comparable.
- The same identifiable input or output slot keeps its place across strip tiles, and a missing slot stays visibly missing. Where stable identity is unavailable, the image is labelled a representative preview.
- Evidence appears incrementally: work started, outputs arriving, score pending, low score on a valid output, evaluator error with an image, execution error without one. Status is legible in words as well as color. Budget exhaustion is neutral when a result exists.
- New activity never moves the reader's selection, scroll position or message subject. Stable URLs reopen a result, and the project root restores the last location. Incorporated source results are marked, and each accepted revision links back to its evidence.

## Boundaries and open decisions

- An upstream gap does not change Studio semantics or give Trellis authority to decide for the operator.
- Only the operator can authorize a render, including when a proposal originated in chat.
- Unresolved: whether a persistent collection of selected images is needed.
