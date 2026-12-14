# Attach references and draft a baseline proposal in conversation

## Outcome

From a blank project, the operator describes what they want, attaches reference images, and receives a reviewable baseline proposal drafted by the Studio Agent. The proposal shows exactly what would run and how its outputs would be scored. The operator can edit it. Nothing renders until a later approval.

## Behavior

- In the Integration conversation the operator states the goal and attaches reference images. Each reference gets a project-local identity and a purpose the operator supplies, such as structure or palette. The operator can also supply an existing workflow for the agent to adapt.
- The Studio Agent replies in the thread and streams its answer. It can ask clarifying questions, inspect installed resources, and draft a new workflow graph or adapt a supplied one. Its workflow complexity follows the goal and the capabilities available.
- The operator can stop a streaming reply. Stopping a reply interrupts only that response and has no effect on anything else.
- The agent proposes a baseline run config. A run config is a versioned Trellis proposal. For a baseline it records the exact starting workflow, the reference bindings, "baseline only" as the intended change, how outputs are scored, the constraints, and the budget for the declared outputs or replicas.
- The workspace shows what will run in plain terms: the references, the change, the checks every output must pass, the optional targets and the budget. Graph and evaluation detail open on demand. A required check says what it measures, whether it applies to each output or to an aggregate, and what evidence satisfies it.
- The operator can edit the draft. Each saved edit and each agent revision is a new version of the proposal. Earlier versions remain reviewable.
- Conversation turns, references and proposal versions survive closing and reopening the project. Reopening restores the thread without replaying a stream.
- The agent can read project evidence and draft proposals in the current thread. It cannot launch execution or perform any other authorized action. Chatting, attaching, drafting, editing and viewing never submit a render.
- The agent receives textual evidence only. The operator has a local way to enter trusted material that keeps it out of the outgoing chat, the stored conversation, errors and logs.
- When the agent, its runtime or installed-resource inspection is unavailable, the operator is told in words what failed and what still works. A malformed or incomplete proposal is shown as such and is never presented as ready to approve.

## Acceptance criteria

1. The operator attaches a reference with a purpose, and it appears in the workspace with a stable identity that survives reopening.
2. From a goal and references, the agent produces a baseline proposal whose displayed summary matches its stored version. Opening graph and evaluation detail shows the same proposal.
3. Editing the draft creates a new version, and the displayed version is identifiable. A proposal changed after it was shown is a different version.
4. Stopping a streaming reply leaves the thread, references and proposal versions intact and does not end other work.
5. After closing and reopening the project, the thread, references and every proposal version are present.
6. No operation in this feature submits a render or changes Main, including every agent tool call.
7. A distinctive trusted value entered through the local path appears in no outgoing chat content, stored conversation, error message or log.
8. A proposal with a missing required piece, such as an unscored output, is flagged and cannot be shown as ready.
9. Agent or runtime failure leaves the project usable, with the failure explained in the thread.

## Scope boundaries

- Excludes approval, execution, results, qualification of real outputs and Main acceptance. The next feature authorizes the displayed proposal and runs it.
- Excludes branches, forks and any thread other than Integration.
- The proposal must be expressible in the form comfy-opt will accept, but this feature does not run comfy-opt. Pass or fail and thresholds are Trellis's: comfy-opt supplies continuous scores and detections, and a missing output or a check without evidence has no verdict rather than failing. Reference bindings are drafted as state in the project repository, which is also the target comfy-opt evaluates.

## Open questions

- Whether the SDK session and transport can recover the thread after reopen, and which agent diagnostics, tool projections and trusted-entry flows are safe to enable. Reading cannot settle these, so the feature plan opens with a spike on them and cuts slices from its findings. The story requires only the outcomes above.
- Whether the agent can reliably emit UI-format workflows. The agent drafts UI format, which is what comfy-opt imports, and adapting a supplied workflow is the preferred path. A finding that it cannot is reported to comfy-opt, which would reopen API-format import.
