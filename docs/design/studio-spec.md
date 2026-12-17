# Trellis Studio — application spec

Project starter · December 14, 2026 · @Jason

> **Historical input with no operative authority.** This is the original application spec, kept whole. Its content was distributed into the product intent and architecture documents, which govern wherever they differ. Several examples here are retired and must not be applied. A qualifying result no longer gates acceptance, so "qualifying baseline," "qualifying evidence" and "any qualifying iteration" are superseded. The `.scratch/mockup/` location for the boards is retired, and the boards now live in `docs/design/mockups/`. The planning dependency table and the two closing milestones were owned by planning and are no longer current.

## Product and planning scope

Trellis Studio is a local web application for one person developing an image-generation workflow. The operator can begin with an intention and reference images, approve a first render, explore several directions, and incorporate a finding into the accepted workflow. The first release supports one open project, ComfyUI text-to-image and image-to-image workflows, and still-image results. Video is a later extension.

Plan a fresh implementation from this specification. The reset retires the existing Trellis application code, tests, implementation plans and CLI as a starting point. The operator uses the web studio. The Round 2 boards in `.scratch/mockup/` supply the visual reference. Use this document for behavior where an illustrative board differs. Prefer existing packages for conversation and UI, Optimus for iterative optimization, comfy-opt for workflow execution and evaluation, and ComfyUI for its render queue.

## A project from first render to Main

A project is a local Git repository with its working files, an Integration conversation, and an accepted line called **Main**. Before the first acceptance it has zero accepted revisions. The operator can close and reopen this empty or partly drafted project.

1. In the Integration conversation the operator describes the goal and supplies references or an existing workflow. The Studio Agent can ask questions, inspect installed resources, and draft a graph or adapt the supplied one. A reference has a project-local identity and an operator-supplied purpose such as structure or palette. Workflow complexity follows the goal and available capabilities.
2. The agent proposes a **run config**. This is a versioned Trellis proposal describing the exact starting workflow, reference bindings, intended change, evaluation, constraints and budget. The baseline proposal includes the runnable graph and how to score its outputs. The UI shows the operator what will run, with graph and evaluation details available on demand. The operator can edit the draft.
3. **Approve and go** authorizes the displayed version. Trellis validates that its inputs and execution target are usable and records the proposal commit against the launch. A changed proposal needs fresh approval. Retrying the same approval returns the same attempt. Drafting, viewing and forking never submit a render.
4. Baseline execution renders and scores the approved workflow. Its budget covers the declared outputs or replicas. It performs zero optimization iterations. The result shows its images, required checks, targets and available evidence. A render failure or incomplete evaluation remains inspectable.
5. **Accept baseline as Main** establishes revision 1 from the selected qualifying baseline. A missed optional target can remain visible at acceptance. The operator can also branch from the baseline or download an output without advancing Main.

## Branches, attempts and conversations

A **branch** is a named line of exploration with its own thread and a sequence of budgeted **attempts**. An **iteration** is one workflow state tried during an attempt, with the evaluation in force, change description, outputs and evidence available for it. Every result link resolves to the same result across branch renames, multiple attempts and project reopens. Optimus experiment numbers are scoped to a run. Trellis references must distinguish two attempts that both produced an iteration numbered one.

**Branch from here** opens a new branch workspace from a Main revision or a recorded branch result. It inherits the exact workflow, evaluation, output references and conversation through the selected point. Capture a durable conversation position with each branchable result, including Main revisions. If the user forks iteration 2 while iteration 4 runs, later messages stay in the parent. Show one linked origin and a fork divider. New instructions modify the inherited state. The new branch starts idle.

The **Studio Agent** can consult eligible evidence from anywhere in the project, including work completed after a fork. It cites the source when bringing a later finding into the child conversation. A finding becomes a constraint only through an explicit proposal and approval. The subject attached to a message is captured when sent. Later selection changes cannot change what “this one” meant. Reading, discussing or selecting a result has no effect on execution.

The user gives direction. Optimus chooses which edits to try within the approved config. A budget of four iterations authorizes bounded exploration and promises no particular four edits. Each attempt starts at an identified workflow commit. Its results remain attributable to that attempt and branch. A completed or stopped attempt can be followed by a newly approved attempt from a selected result.

## Execution and control

Different branches, including an integration, can have work in flight independently. Each branch has at most one active attempt, including while paused. Draft changes on a new fork or after the attempt closes. Isolate concurrent attempts from each other's Git checkout, worktrees, artifacts and cancellation. ComfyUI owns render scheduling. A shared GPU may serialize renders while the operator inspects or discusses any branch.

| Control | Observable behavior |
| --- | --- |
| Pause | Finish the current iteration and prevent the next one from starting. Show Pausing until the boundary is reached. Offer Pause when there is further work to hold. |
| Resume | Continue the same approved attempt with its remaining budget and history. |
| Stop | Discard that attempt's pending work and request termination of its active work as soon as supported. Show Stopping until the outcome is known. Preserve completed results and other attempts. |
| Stop reply | Interrupt only the streaming agent response in that thread. |

Closing a browser leaves active work running. Reopening shows the actual state. If execution is interrupted or its owner is lost, reconcile completed work and identify the interruption before allowing further execution. A stale status report must never leave an attempt apparently running indefinitely. Recovery must preserve user changes and avoid terminating unrelated processes or another branch's render. An attempt also survives a Trellis server restart. On return, Trellis observes the same execution or its completed result.

## Evaluation and integration

A workflow may produce several outputs, partial results or none. comfy-opt's planned evaluator scores decoded seed replicas and reports aggregate metrics. Trellis uses the versioned evaluation to determine **qualification**. Each required check specifies what it measures, whether it applies per output or to an aggregate, and what evidence satisfies it. A mandatory check with missing evidence stays unverified. Optional targets express preferences. For example, an acceptable median silhouette score cannot establish that every required output passed its silhouette check.

An **integration** is an Optimus attempt to adapt a finding onto current Main. Any exploration, including a deeply nested one, can contribute directly. The operator incorporates multiple findings in sequence. One integration can be open from creation until acceptance or decline.

1. **Use in Integration** creates a draft from the current accepted revision. Show both “Starting from Main · revision 4” and “Using Rain on glass · iteration 2.” The source supplies workflow differences and evaluation evidence. Main may have advanced substantially since the source forked.
2. The proposal identifies the incoming mechanism, the criteria the attempt must demonstrate, Main's checks to preserve, and which incoming checks the operator would carry forward. **Approve and go** authorizes Optimus to adapt the mechanism and iterate. A previously approved exception may be applied with a citation. Surface unresolved conflicts to the operator through the Integration thread. Separate workflow modes require explicit user direction.
3. Review uses the same iteration cards and controls as exploration. Show a failed check beside its affected output. Reaching a budget limit, encountering an execution error, and discovering a creative tradeoff are distinct outcomes. Any qualifying iteration can be selected, including one earlier than the tip.
4. The operator may explicitly revise criteria or authorize a new exception in a versioned draft. **Revalidate** scores the retained outputs under the revised evaluation and links the new evidence to those outputs. Preserve earlier evidence. If an output is absent or a check requires new renders, explain what is missing and seek a new execution approval.
5. **Accept iteration N into Main** shows the proposed workflow and policy changes. Publish one new Main revision from the selected workflow commit, the approved evaluation version and qualifying evidence against the identified Main base. Preserve provenance to both the integration result and the source exploration. Later iteration edits must never enter through selection of an earlier result. If the base or evidence changed after review, refresh validation and approval. Retrying acceptance must not advance Main twice.
6. **Decline** closes the integration and leaves Main at its current revision. The attempt, results, discussion and source links remain inspectable and branchable. Acceptance also preserves unselected results.

## Project storage and evidence

The local project directory is the unit of recovery. Git versions workflows, run configs, evaluations, lineage and accepted revisions. Project-local durable files hold reference and output media, conversation history and fork positions, execution evidence and last workspace location. Git checkout alone need not reproduce untracked media or conversations. Caches are rebuildable. No separate database service is required.

Before releasing an execution target, retain its referenced commits, artifacts and evidence in the project. A missing artifact has a visible unavailable state. Download an individual output, inspect its origin, and export or open a selected workflow in ComfyUI independently of Main acceptance. A persistent collection of selected images remains an open product choice.

## Studio Agent and trust

Use the Python Claude Agent SDK through FastAPI. The Studio Agent responds to user messages. Experiment events update the workspace directly. Each active thread can stream independently. Disable general shell, filesystem and Git tools. Scope reads and draft writes through Trellis operations.

| Capability | Scope |
| --- | --- |
| Read project evidence | Inspect Main, branch lineage, iterations, workflow summaries and diffs, evaluation versions, scores, errors and installed resources. Compare iterations and cite stable result links. |
| Draft | Propose versioned run configs with rationale in the current branch. The Integration thread can draft the initial baseline while Main is empty, or edit the open integration. Only the draft operation can write on the agent's behalf. |
| Authorize | User actions launch execution, pause, resume, stop, revalidate, accept or decline. A conversational recommendation never performs those actions. |

The agent receives textual evidence. Visual judgments come from the evaluator or operator. Preserve comfy-opt's trusted-content boundary across agent tools, chat, session persistence, errors and logs. Frontier-tier tools receive permitted handles, workflow representations and scrubbed observations. Resolved trusted values and media stay with the local operator or designated trusted tier. Give users a local path for entering trusted material that keeps it out of outgoing chat and general conversation history. Validate tool permissions at the operation boundary.

## Studio workspace

Use the Round 2 laptop layout with a collapsible project sidebar (232 px), central result workspace and collapsible conversation (360 px) at the reference viewport of 1440 × 900. Integration opens on accepted Main with its revision strip, preserved checks and any pending review. The sidebar lists explorations, fork origins and concise status. Selecting a branch opens its thread. A removable composer chip identifies the result under discussion.

Group the iteration strip and controls by attempt. The focused result shows what changed, images and outcome first. Select a thumbnail for the iteration gallery. Scores, evaluator observations, workflow diff and provenance open on demand. Compare two results across branches or against Main. Show score deltas only when the underlying measures are comparable. Keep the same identifiable input/output slot across strip tiles where possible. Leave a missing slot visibly missing. Where stable identity is unavailable, label the image as a representative preview.

Show evidence incrementally: work started, outputs arriving, score pending, low score on a valid output, evaluator error with an image, or execution error without one. Status must be legible in words as well as color. Keep budget exhaustion neutral when a qualifying result exists. New activity never moves the reader's selection, scroll position or message subject. Stable URLs reopen a result. The project root restores the last location. Mark incorporated source results and link each accepted revision back to its evidence.

## Application boundaries

Use React, TypeScript, Vite, Material UI, assistant-ui primitives with ExternalStoreRuntime, React Router and TanStack Query. FastAPI and Pydantic serve a loopback API and the built frontend. Generate TypeScript API types from OpenAPI. Keep transient UI state local to components. REST handles commands. A project-wide SSE stream carries scoped changes to attempts, results, drafts, integrations and replies. Reconnection must converge on current durable state even if an event occurs between fetching a snapshot and establishing the stream. Restore persisted conversation turns without requiring token replay.

Exercise real application routes and Git behavior in routine tests with external execution and agent calls substituted at their boundaries. Use Vitest, React Testing Library and Playwright where appropriate. Simulated generation belongs in tests. A real render or paid endpoint smoke test requires specific operator authorization.

## Planning dependencies

These contracts need verification against the sibling versions selected for implementation. Preserve the studio semantics when an upstream capability needs work.

| Question for planning | What is already known |
| --- | --- |
| How should Trellis materialize a draft and run only the baseline? | comfy-opt plans workflow import, goal axes and pinned inputs. Trellis owns proposal authoring and translation. Optimus evaluates a baseline before entering its optimization loop. |
| How will the selected Optimus interface support isolated execution, progress and budget accounting? | Optimus switches the target checkout to a run branch and uses per-iteration worktrees. Its Python interface exposes iteration observers and boundary cancellation. Cancellation terminates the run. Abandoned iterations have separate accounting. Establish true resume and disclose baseline, replica and abandoned-work costs in the approved budget. |
| What evidence can the adapter supply for qualification and revalidation? | Aggregates alone cannot prove per-output thresholds. Establish output identities, evaluation versions, partial-batch behavior and access to retained outputs. The existing Optimus evaluate command executes the runner before scoring. |
| Can the session and transport APIs recover the required thread and attempt state? | Verify project-local SDK session placement, transcript access through compaction, exact fork positions, concurrent replies, and reconnect during active work. Validate evidence that an attempt has halted before presenting recovery actions. |
| Which diagnostics and input paths are safe for each agent endpoint? | Confirm the tool projections, trusted-entry UX and retention behavior before enabling project-wide reads. Raw runner errors may contain sensitive content. |

The first end-to-end planning milestone is a blank project, attached references, an agent-authored baseline proposal, explicit approval, a scored image and a successful reopen of that same result. The next walkthrough forks it, explores independently, then accepts a qualifying integration result and traces it from Main.
