# Attach references and draft a baseline proposal in conversation

## Outcome

From a blank project, the operator describes what they want, attaches reference images, and receives a reviewable baseline proposal drafted by the Studio Agent. The proposal shows exactly what would run and which measures and elements the operator requested. The operator can edit it. Nothing renders until a later approval.

## Behavior

- In the Integration conversation the operator states the goal and attaches reference images. Each reference gets a project-local identity and a purpose the operator supplies, such as structure or palette. The operator can also supply an existing workflow as a starting point.
- The Studio Agent briefly clarifies the goal and calls the draft tool with the operator’s instructions and selected inputs. Its streamed reply explains the proposal.
- The operator can stop a streaming reply. Stopping a reply interrupts only that response and has no effect on anything else.
- The versioned run config records the starting workflow, bindings, baseline-only intent, evaluation, seeds and output budget.
- Show the requested score axes and element goals. Required and forbidden elements are explicit search constraints. Optional elements and score preferences are distinct. Preserve notes as notes. Graph and evaluation details open on demand.
- The operator can edit the draft. Each saved edit and each agent revision is a new version of the proposal. Earlier versions remain reviewable.
- Conversation turns, references and proposal versions survive closing and reopening the project. Reopening restores the thread without replaying a stream.
- The agent can read the project's references and the proposal versions, and draft proposals in the current thread. It cannot launch execution or perform any other authorized action. Chatting, attaching, drafting, editing and viewing never submit a render.
- When the agent or its runtime is unavailable, the operator is told in words what failed and what still works. A malformed or incomplete proposal is shown as such and is never presented as ready to approve.

## Acceptance criteria

1. The operator attaches a reference with a purpose, and it appears in the workspace with a stable identity that survives reopening.
2. From a goal and references, the agent produces a baseline proposal whose displayed summary matches its stored version. Opening graph and evaluation detail shows the same proposal.
3. Editing the draft creates a new version, and the displayed version is identifiable. A proposal changed after it was shown is a different version.
4. Stopping a streaming reply leaves the thread, references and proposal versions intact and does not end other work.
5. After closing and reopening the project, the thread, references and every proposal version are present.
6. No operation in this feature submits a render or changes Main, including every agent tool call.
7. A draft missing a required input, such as a workflow or output count, shows what is missing before approval.
8. Agent or runtime failure leaves the project usable, with the failure explained in the thread.

## Scope boundaries

- Approval, execution and results belong to [baseline execution](../baseline-execution/story.md).
- Excludes branches, forks and any thread other than Integration.
- The [project content story](../project-content/story.md) covers access to evidence.
- Keep bindings with the proposal for import into the per-attempt target.
