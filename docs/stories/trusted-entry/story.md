# Enter trusted material locally and let the agent read project evidence safely

## Outcome

The operator can give Trellis material that must never leave their machine, such as a private key or a licensed image, through a local path that keeps it out of the Studio Agent's reach. The agent can then read project evidence through projections that are scrubbed of that material. A trusted value never appears in the outgoing chat, the stored conversation, an error message or a log.

## Behavior

- The operator enters a trusted value through a local entry path that never touches the agent or the conversation store. The value is stored outside Git and outside the agent's session files, readable only by the operator's account. The agent sees only the value's handle name.
- The entry path reveals nothing about the value in what it returns, including its length or a hash, and it logs error classes only. A rejected or malformed submission echoes no part of the input.
- Before Trellis sends text to the agent or writes a log line, it checks the text against the registered values. A value the operator pasted into the chat without registering it cannot be detected, and the operator is told that this limits the guarantee.
- The agent reads project evidence through typed projections that carry no free-text widget values and no host paths: workflow summaries, installed resources as names and versions, media as opaque identifiers with their purposes, recorded baseline results as scores, check results and failure kinds with no engine message text, Main revisions and forks as identifiers, source references and titles, and trusted values as handle names. Provider and runner error text is classified before display and never shown or logged raw.
- A failure of any projection or of the entry path is explained in words and leaves the project usable.

## Acceptance criteria

1. A distinctive trusted value entered through the local path appears in no outgoing chat content, stored conversation, error message or log, including after the agent calls every tool it has.
2. The entry path's responses and its error responses contain no part, length or hash of the submitted value.
3. A workflow summary, installed-resource list, media listing, and result, Main revision and fork projection returned to the agent contain no free-text widget value, host path, engine message text or trusted value.
4. A trusted value is not present in the project's Git history or the agent's session directory.
5. A value pasted into the chat without being registered is not claimed to be protected, and the operator is told so.
6. A projection or entry failure leaves the project usable, with the failure explained in words.

## Scope boundaries

- Excludes giving trusted values to a sibling engine. That needs comfy-opt's handle resolver and its redaction, which are requests in the roadmap's sibling ledger. Until then no live run uses confidential content.
- Excludes projections of evidence that does not exist yet, such as explorations. The features that introduce them add their own projections. Baseline results, Main revisions and forks exist and are in scope.

## Open questions

None for the operator's behavior. Intake settles how the entry path is surfaced in the interface, such as a command or a form, and which existing spike findings carry into the plan.
