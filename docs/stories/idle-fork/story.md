# Fork a recorded result into an idle workspace

## Outcome

The operator opens a new workspace from a recorded result, or from a Main revision once one exists, and continues the conversation from exactly that point. The workspace inherits the workflow, evaluation, output references and conversation through that point, shows where it came from, and runs nothing. The operator can fork a baseline that was never accepted.

## Behavior

- **Branch from here** is available on a recorded result and, when one exists, on a Main revision. Forking never submits a render, never changes Main and never changes the source.
- The new workspace starts idle. It inherits the source's exact workflow, evaluation, output references and the conversation through the source's recorded position. It shows one linked origin and a fork divider at that position.
- A source result that predates conversation positions, or whose position is unknown, is forked from the start of the conversation, and the operator is told the position is unknown. It is never guessed.
- Messages sent in the parent after the fork point stay in the parent. Messages in the fork stay in the fork. New instructions in the fork modify the inherited state and produce a new proposal version in the fork only.
- Forking the same source twice makes two distinct workspaces. Retrying one fork request, including after a restart, returns the same workspace and never makes two.
- The sidebar lists the fork with its origin and concise status. The fork has a stable link that reopens the same workspace after rename, restart and reopen, and the origin link resolves to the same source result.
- A fork from a source whose artifacts are gone still opens, with the missing artifacts shown as unavailable.
- A fork that cannot complete explains why in words, leaves the source and project unchanged and leaves the project usable.
- Results, errors and logs follow the trusted-content boundary. A fork inherits references and handles, never trusted values.

## Acceptance criteria

1. Forking an unaccepted baseline opens an idle workspace with the source's workflow, evaluation, output references and conversation through its recorded position, and starts no execution.
2. The fork shows a linked origin and a fork divider at the recorded position, and the origin link opens the same source result.
3. A source with no recorded position forks from the start of the conversation and says the position is unknown.
4. A message sent in the parent after the fork point never appears in the fork, and a message in the fork never appears in the parent.
5. An instruction in the fork changes only the fork's proposal. The source and Main are unchanged.
6. Retrying the same fork request returns the same workspace. Forking twice from one source makes two workspaces.
7. The fork and its origin reopen from stable links after rename, restart and reopen.
8. A fork of a result with missing artifacts opens, with those artifacts unavailable.
9. No fork operation starts a render, including every agent tool call.
10. A distinctive trusted value appears in no fork, error message or log.

## Scope boundaries

- Excludes running attempts in a fork. That is the exploration feature, which also waits on Optimus concurrent-run isolation.
- Excludes accepting from a fork and integrating a finding.
- Excludes Main revisions as a source until Main acceptance has merged. Until then only recorded results are forkable.

## Open questions

Intake settles how the conversation prefix is stored for a fork and whether the Studio Agent's session is continued from the position or rebuilt. The project shell and proposal features' spike findings on session recovery bear on this.
