# Project intent

Trellis is the orchestrating layer above optimus (the closed-loop chain optimizer) and comfy-opt (an optimus platform adapter for ComfyUI workflows). A task is a ComfyUI workflow plus a goal spec and constraints. Trellis sets up, runs and supervises an optimus chain against a live ComfyUI and returns a result: the winning iteration, a run report and an exported workflow.

## Users and scope

The operator is one engineer on one GPU box, working from a local CLI and, later, a local web GUI. Trellis is not a hosted service and has no notion of multiple users, tenants or remote workers. ComfyUI optimization is the only task type and ComfyUI the approved initial generation platform. The step from task to experiment target sits behind one narrow seam so another platform could be added later, but no second platform is built or designed now. Adopting MFLUX is a separate future decision.

Version one is an optimization studio: the operator keeps several tasks in flight, and within a task tries several named chains from the same baseline and goal. A task groups work toward a goal. A chain is an independent experiment history with its own budget, outputs and controls. A target is the git repository in which optimus executes a chain. The operator moves between tasks, returns to any chain by a stable link, stops one chain while another continues, and compares two iterations side by side: what changed in the workflow or recipe, what it did to the image and scores, and which result to export. The operator, not Trellis, directs which chains exist and chooses what to export. Automatic cross-chain exploration, where Trellis proposes and schedules chains itself, is a later feature.

Trellis has two front ends over one set of operations: a CLI and, later, a local web GUI. The GUI lets the operator see tasks, chains, history and iteration results (images, video, metrics, evaluator prose, the commit trail, and textual diffs of surfaces and the API workflow), compare iterations, and then set up, start, stop, resume and decide: confirm the setup gate, pick a winner, export. It never renders or edits node graphs; graph viewing and editing stay in ComfyUI, which Trellis opens through an export and a link. A run continues when either front end closes.

In version one a human stays in the agent-assisted setup step: model-family selection, goal axes and the trusted sidecar. Trellis runs the import, presents the setup brief, and refuses to start a chain until the scaffold check passes and the engineer has confirmed the setup. Automating that step is a later feature.

## What Trellis owns

- Task intake: turning a request (workflow, goal, constraints, budget) into an experiment target, including goal-spec authoring, trusted-sidecar handling and axis tuning.
- Experiment lifecycle: tracking pending, running, halted and done, read from git and optimus outputs.
- Resource management: starting or attaching to ComfyUI, verifying its health, the MCP server and the VLM endpoint, serializing access to the ComfyUI queue, and placing endpoint-tier configuration and credentials.
- Supervision: long-run progress, detach and reattach, interrupt behavior, and classifying a halt as retryable or needing the operator so it can be retried or surfaced.
- Results: winner selection, export, a run report and links back to the commit trail.
- Studio navigation: registered targets, the tasks and chains on them, stable links to each, and manual comparison of iterations across chains.
- Visualization and control: the CLI and the local web GUI described above.
- Staying in step with optimus and comfy-opt: Trellis states which versions of each it supports, checks that at startup, and keeps a ledger of the changes it needs from them. It requests only additive changes. Anything that would break a frozen wire schema is the owner's decision before a request exists.

## What Trellis does not do

- Trellis does not run optimization iterations itself or call LLMs in version one; optimus does. Trellis only provisions endpoint configuration.
- Trellis does not execute ComfyUI workflows; that stays behind comfy-opt. Trellis talks to ComfyUI directly only for lifecycle and health.
- Trellis does not render or edit ComfyUI node graphs.
- Trellis does not weaken the structural trust model. Trusted content reaches only the local endpoint tier, and Trellis never routes it to the frontier tier. The local operator may view and edit trusted content in either front end; it is never written to committed files, Trellis logs or run records, or any frontier-tier endpoint.
- Trellis does not change optimus or comfy-opt wire schemas. It treats them as frozen.

## Unresolved boundaries

- Whether Trellis keeps any store of its own beyond git, optimus outputs, a small run record and a registry of target paths. A rebuildable local index is considered only if cross-target lookup proves slow; no database service is planned.
- How several active chains share generation capacity. The shared-capacity proof settles this before concurrent live rendering is claimed.
- Which optimus and comfy-opt outputs are already machine-readable, and which need changes upstream. The first roadmap feature settles this by experiment.
- The long-run experience: progress format, detach and reattach mechanism, and what interrupting a run commits.
- The default VLM endpoint and where LLM credentials live.
- The GUI's frontend framework, which its first feature chooses by spike.
