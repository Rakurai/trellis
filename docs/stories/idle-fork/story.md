# Fork a recorded result into an idle workspace

## Outcome

The operator opens a new workspace from a recorded Studio result and continues the conversation from exactly that point. The workspace inherits the workflow, evaluation, output references and conversation through that point, shows where it came from, and runs nothing. The operator can fork a baseline that was never accepted.

## Behavior

- **Branch from here** is available on a recorded result. Forking never submits a render, never changes Main and never changes the source.
- An empty source conversation gives an empty prefix. If the recorded position exceeds the available history, explain that the exact prefix cannot be copied.
- Copy the conversation through the recorded position and add a divider with the origin link.
- Messages sent in the parent after the fork point stay in the parent. Messages in the fork stay in the fork. New instructions in the fork modify the inherited state and produce a new proposal version in the fork only.
- Forking the same source twice makes two distinct workspaces. Retrying one fork request, including after a restart, returns the same workspace and never makes two.
- The sidebar lists the fork with its origin and concise status. The fork has a stable link that reopens the same workspace after rename, restart and reopen, and the origin link resolves to the same source result.
- A fork from a source whose artifacts are gone still opens, with the missing artifacts shown as unavailable.
- A fork that cannot complete explains why in words, leaves the source and project unchanged and leaves the project usable.
- A fork inherits the source's references. Errors and logs carry diagnostics only.

## Acceptance criteria

1. Forking an unaccepted baseline opens an idle workspace with the source workflow, evaluation, original references, their purposes and bindings, and the source output slots. Nothing runs.
2. The fork shows a linked origin and a fork divider at the recorded position, and the origin link opens the same source result.
3. An empty conversation starts at the divider. Refuse to fork if the recorded prefix is longer than the available log.
4. A message sent in the parent after the fork point never appears in the fork, and a message in the fork never appears in the parent.
5. An instruction in the fork changes only the fork's proposal. The source and Main are unchanged.
6. Retrying the same fork request returns the same workspace. Forking twice from one source makes two workspaces.
7. The fork and its origin reopen from stable links after rename, restart and reopen.
8. A fork of a result with missing artifacts opens, with those artifacts unavailable.
9. No fork operation starts a render, including every agent tool call.
10. A fork's error messages and logs carry diagnostics only.

## Scope boundaries

- Launching an exploration is separate from opening the workspace.
- Excludes accepting from a fork and integrating a finding.
- Starting directly from a Main revision or an external commit is separate.
