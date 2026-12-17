# Register confidential text locally and let the agent read project evidence safely

## Outcome

The operator can register confidential text, such as a private key or a codename, through a local path that keeps the value out of the Studio Agent's reach, and can then discuss it by its public handle. Trellis keeps a registered value out of everything it sends to the agent, out of newly persisted conversation, and out of errors and logs. The agent reads project evidence only through projections that carry no free text the operator or an engine wrote.

Trusted files and images are not part of this outcome. The reference-image attachment path does not imply confidential-media support.

## Behavior

- The operator registers a trusted value from a form in the Studio. The value travels in a request body to a loopback endpoint and appears in no URL, browser storage, response body or request diagnostic. It is stored outside Git and outside the agent's session files, readable only by the operator's account. The agent sees only the handle name, and the handle name is a public identifier, and the form says so.
- Any nonempty text is accepted. There is no length floor. The form says that a common value can block ordinary messages, and the operator can replace or remove it at any time.
- The entry path reveals nothing about the value in what it returns, including its length or a hash. It logs error classes only. A rejected or malformed submission echoes no part of the input.
- Replacing a value changes what the handle names from then on. Deleting a handle leaves it unresolved. Neither silently changes what an already approved run will consume.
- Before Trellis sends anything to the agent, it checks the assembled input against the registered values by exact match. The input includes the operator's message, the replay of an inherited conversation when a fork's first agent call starts a new session, and the results of the agent's tools. A message that matches is refused before it is stored or sent, and the refusal says a trusted value was detected without echoing any of it. Inherited content that now matches is withheld from the new session, and the historical thread is not rewritten. A value registered today cannot protect conversation that was sent or stored before.
- A value the operator pasted into the chat before registering it cannot be detected. The operator is told that this limits the guarantee. The guarantee is exact matching on text before serialization. It does not cover encoded or transformed forms of a value.
- Logs and errors carry operation identifiers and classified failures. Raw runner, provider and SDK diagnostic text, which can echo content, is suppressed at its source and never shown or logged.
- The agent reads project evidence through typed, allowlisted projections with no free-text widget value, host path, filename, operator-authored title, free-text purpose or engine message text. The projections cover workflow summaries, installed resources as names (ComfyUI reports no version for a node type or model), media as opaque identifiers, recorded baseline results as scores, check results and failure kinds, Main revisions and forks as identifiers, and trusted values as handle names. The existing reference listing is tightened under the same rule. A proposal version read is the exception: it still shows the node titles, check ids, labels and measures, constraints and readiness messages the agent needs to revise a draft. `docs/architecture.md` lists these as open input paths.
- A failure of any projection or of the entry path is explained in words and leaves the project usable.

## Acceptance criteria

1. A distinctive trusted value registered through the local path appears in no content sent to the agent, no newly stored conversation, no error message and no log, including after the agent calls every tool it has.
2. The entry path's responses and its error responses contain no part, length or hash of the submitted value, and its request diagnostics hold none of it.
3. A message that contains a registered value is refused before it reaches the stored thread or the agent, in the Integration thread and in a fork, and the refusal does not echo it.
4. A fork whose inherited conversation contains a value registered after that conversation was written starts its agent session without that content, and the stored fork thread is unchanged.
5. Malformed output from the agent runtime puts no part of a registered value in an error or log.
6. A projection returned to the agent contains no free-text widget value, host path, filename, operator-authored title, free-text purpose, engine message text or trusted value. A proposal version read may show the authored draft text named above, but never a trusted value.
7. A trusted value is not present in the project's Git history or the agent's session directory.
8. The operator is told that a value pasted before registering is not protected, and that a common value can block ordinary messages.
9. Replacing or deleting a handle is explained in words and does not change an approved run. No run consumes a trusted value yet, so the second half holds by construction until one does.
10. A projection or entry failure leaves the project usable, with the failure explained in words.

## Scope boundaries

- Excludes giving trusted values to a sibling engine. That needs comfy-opt's handle resolver and its redaction, which are requests in the roadmap's sibling ledger. Until then no live run uses confidential content.
- Excludes trusted files and images. Revisit when a consumer and a storage design exist.
- Excludes a general-purpose secret scanner, and protection for encoded forms of a value until an actual boundary requires one.
- Excludes projections of evidence that does not exist yet, such as explorations. The features that introduce them add their own projections.

## Open questions

None for the operator's behavior. Which tools return which projections is settled in the slice plan, in the order evidence is delivered.
