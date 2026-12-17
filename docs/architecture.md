# Architecture

This document owns approved engineering structure and constraints. Unresolved questions are listed last and are not approved design.

## Code ownership

Minimize the code Trellis must maintain across implementation, testing and upgrades. Use a suitable existing capability from the platform, standard library, sibling engine or an established maintained package, including a new dependency when it reduces that burden. Compare the integration work with the full cost of owning the equivalent behavior and its edge cases. Dependency count alone carries no architectural weight.

Trellis associates user actions and conversations with producer records. Use Git for ancestry and actual differences, Optimus for experiment history and execution, and the adapter for artifact identity and evidence. The operator owns acceptance. Extend a provider only for a demonstrated gap in its public interface.

## Stack and process shape

- Frontend: React, TypeScript, Vite, Material UI, assistant-ui primitives with ExternalStoreRuntime, React Router and TanStack Query. Prefer existing packages for conversation and UI over custom implementations.
- Backend: Python with FastAPI and Pydantic, serving the API and the built frontend on loopback only. The Studio Agent uses the Python Claude Agent SDK behind this backend.
- Engines: Optimus performs iterative optimization, comfy-opt executes and evaluates workflows, and ComfyUI owns its render queue. They are sibling projects. Trellis consumes their contracts. Each sibling owns changes to its contract.

## Interface

- REST carries commands. Pydantic models own wire shapes, and TypeScript API types are generated from the OpenAPI document and never hand-written.
- One project-wide server-sent-event stream carries scoped changes to attempts, results, drafts, integrations and replies. After a reconnect, a client converges on current durable state even when an event occurred between fetching a snapshot and establishing the stream.
- Persisted conversation turns restore without replaying tokens. Each active thread streams independently.
- Transient UI state stays local to components. The server exposes repository-backed state to the UI through TanStack Query.

## Identity and lineage

- Resolve a selected experiment by its project, run and immutable commit. Preserve the producer’s experiment identity. A display name, iteration number alone or latest branch tip cannot substitute for the selected record.
- Keep the conversation anchor when one exists. A thread with no chat still exposes its branch. A message records its subject when sent.
- A launch records the proposal commit it was approved against. Approval is idempotent per displayed proposal version.
- Accepting into Main is idempotent and checks the Main base it was reviewed against.

## Repository layout

The Python package is `src/trellis_studio/` and its tests are in `tests/`, managed by `uv` from the root `pyproject.toml`. The frontend is in `web/`, managed by npm. The backend's OpenAPI document is committed as `web/openapi.json`, and the TypeScript API types are generated from it. The backend serves the built frontend from `web/dist`. The studio binds only to `127.0.0.1` and refuses requests whose client address or `Host` header is not loopback.

## Storage and recovery

Treat the selected Optimus repository as the authoritative experiment history. Discover committed experiments through supported Git and Optimus interfaces and resolve evidence through the producer's records. Do not require an import, checked-out run branch, Studio marker, generated attempt, conversation or cache. A browse must leave refs, index, working files and producer artifacts unchanged. Keep annotations separate from engine facts. If two sources disagree, show the discrepancy and retain the identity of each source.

Validate run and output identities and file access before exposing media. Interpret evaluator fields independently. A reader that cannot interpret a score can still display an attributable image. Reading project data never authorizes execution.

Use the full measured parent commit recorded by Optimus for the default workflow comparison. Keep chronological history separate. Show an unresolved base when a new record lacks a verifiable parent. Never substitute the branch tip or infer a base from scores. Read archived records under their original semantics, preserving historical outcomes, real descriptions and evidence. Keep historical interpretation confined to reading. New launches use only the supported provider contract. Surface obsolete settings for correction before launch. Never translate them into new execution instructions or retry on an older engine.

Resolve a committed output through the final experiment record. Distinguish execution attempts even across repairs and retries. Never substitute an earlier attempt’s file when the final image is missing. A Git clone can preserve comparisons without containing the media.

### Writable Studio projects and compatibility

Studio creates and reopens the following format. Preserve its records across upgrades. A standalone evaluation is distinct from a committed Optimus experiment.

- Writable Studio state requires a committed `trellis-project.json` marker at `HEAD` in the repository root (integer format 1). Leave an interrupted creation untouched if the marker commit is missing. Never apply this requirement to external history browsing. Creation refuses a nonempty destination and uses a fixed Trellis identity for a marker-only initial commit on `main`, independent of user hooks, signing and branch defaults. A process-scoped advisory lock inside the Git directory protects the writable project and releases on crash. A refused open changes nothing.
- A Studio root can contain a separate imported target for each baseline attempt. Keep the outer project’s UI records distinct from the inner target’s history. Do not reconstruct a run branch from a proposal ref.
- Startup chooses the project once: a path given on the command line, resolved against the working directory, takes precedence, otherwise the recorded project. A project that fails to open is reported on the studio view with its failure kind and message and is never presented as empty. A failed given path does not fall back to the record, and a failed open leaves the record unchanged.
- The last viewed location is `.git/trellis-studio/location.json` (`format` 1 and a `location` identifier), written atomically when the operator views a location. It sits inside the Git directory, so it is never versioned and never appears in the working tree. A missing or unusable file means the default location, Integration.
- Preserve stable addresses for Integration, results, Main revisions and forks. Existing location records store the route without its leading slash. Restore the stored location at the root. Fall back to Integration when the stored location has disappeared. The backend validates a direct address before recording it and explains an invalid address without saving it.
- Proposal versions are commits on the dedicated ref `refs/trellis/proposal/integration`, a line of history that starts at its first version and shares nothing with Main or the project's branches. A fork's line is the exception: it descends from the version it was forked at. A save writes a commit without a checkout and moves the ref only if it still holds the commit the save read. It never touches the working tree, the index or the checked-out branch. A proposal is not a Main revision, so no branch holds it, and a refused save cannot disturb the working tree. The ref keeps its commits reachable, and an execution reads a version by its commit identifier. One local operator's repository directory is the unit of recovery, so a plain clone or push does not carry the ref unless it is named.
- Main revisions follow the first-parent history of `main` under a fixed Trellis identity. The marker is not a revision. The first acceptance creates revision 1. Treat an unreadable revision record as a failure. Preserve the parent tree except for revision files. Store the exact approved workflow and run config bytes, revision number, source version, evaluation, attempt, conversation position and evidence snapshot. Use retained evidence with per-image attempt, slot and SHA-256 identity. Images remain unversioned in the attempt. Removing the engine directory must not invalidate a revision. Missing images remain explicitly unavailable.
- Only explicit acceptance advances Main. For the first revision require empty Main, a completed attempt and an applicable workflow. Bind review to the digest of the evidence snapshot and Main tip. Return an existing revision for a retry. Use one writer and compare-and-swap from the reviewed tip. When the root checks out Main, refuse unsafe overwrites before publication, synchronize the index and working tree and restore the ref on failure. An ordinary fast-forward risks changing files before the ref moves. Otherwise move only the ref. This check does not cover Main checked out in another linked worktree. Classify Git refusals independently of locale.
- The Integration thread is kept under `.git/trellis-studio/threads/integration/` as a thread record (the Trellis-generated agent session id and whether the session was established) and an append-only turn log, with each reference's media and metadata under `references/<id>/` and the agent's state under `agent/`. The turn log is authoritative. A reply with no end record and no live task is shown as partial, so a crash and a graceful shutdown recover the same way, and reopening renders from the log without starting the agent. The next message resumes the session by id. A shutdown waits for an operation the agent has under way, so its version and its thread note are both stored.
- Forks have independent thread storage and a proposal ref at `refs/trellis/proposal/<fork-id>` rooted at the exact source version. Preserve the copied conversation prefix and divider. Never move the source ref or alter the parent log. Derive workspace identity from the client request ID and publish the fork record atomically last, so a retry completes the same workspace even after interruption.
- A fork's record holds its request identifier, its origin (the source attempt, the run config version commit, and the position as recorded with what was done with it), its title and its creation time. Renaming a fork rewrites only the title, atomically, after trimming it to between one and eighty characters with no control characters, and changes no identifier, address, origin, thread, line or session. A `fork.json` that exists but cannot be read or validated is a damaged fork, never an absent one: every route that addresses it names the damage in words, nothing rewrites it, and the project and the other forks stay usable.
- Until launching from a fork is supported, refuse a fork-only version at approval, retry and launch. The inherited version remains available through Integration.
- A fork's agent session is rebuilt, never continued. The thread record starts with a fresh session id and the session not established, and creating a fork touches no agent session. The fork's first message starts a new session that carries the prefix rendered from the fork's turn log, and later messages resume that session by id. A position counts turn log records and the log holds no SDK entry identities, so no recorded position maps to a transcript entry, and the SDK transcript is not the history of record.
- Referenced commits, artifacts and evidence are retained in the project before an execution target is released. A missing artifact has a distinct unavailable state.
- Each attempt is a directory `.git/trellis-studio/attempts/<id>/`. Its record `attempt.json` holds the run config version, the declared seeds and budget, which reference fed which slot, the engine's process identity, the state, the conversation position, the attempt it reruns if any, and once terminal the retained result. Retained output images sit beside it, written atomically, and the record is written last. A directory without a record, which a crash between launch and record leaves, is ignored and logged once by name, and a record that exists but cannot be read is a failure. Trellis never adopts or stops the engine such a crash left running. A record that says running is reconciled when it is read: a manifest decides finished whatever the process is doing, a process that is gone with no terminal report makes the attempt interrupted, and a process whose id was reused by another start time counts as gone. Recovery signals no process.
- An approved execution has a lifetime independent of the Trellis server. Optimus can progress and finish while Trellis is offline, without calling back into it. On startup Trellis reads repository evidence and reconnects to any active execution. After an actual execution interruption, completed work is reconciled from durable evidence and halted state is verified before recovery actions are offered. Recovery acts only on processes and checkouts the attempt owns.

## Execution isolation

Before enabling simultaneous attempts, verify they cannot alter each other's checkout, history, artifacts or cancellation. The mechanism that delivers this is open: a linked worktree still shares Git state with its repository, so execution work must establish which arrangement, together with Optimus's own isolation, meets the requirement. Trellis does not assume exclusive GPU access.

## Studio Agent

The operator can prepare the same action directly or through a brief goal conversation. The agent can assemble scoped tool arguments. Only the operator can authorize an execution or a change to Main. The current tool set supports draft writes only. Browsing must work without creating an agent session.

- General shell, filesystem and Git tools are disabled for the agent. Reads and draft writes go through Trellis operations, and permissions are validated at the operation boundary.
- Scope reads to the active project and versioned drafts to the current branch. An initial baseline draft requires empty Main. Operator authorization is external to the agent. Future controls over the run or Integration must remain inaccessible to agent writes.
- The agent runs with no built-in tools, only an in-process server of Trellis operations behind an explicit allow-list, no setting sources or skills, verbatim prompts and a minimal environment. A pre-tool hook denies every other tool by name and logs names only. The SDK version is pinned. Each project keeps the agent's configuration and session state inside `.git/trellis-studio/`, so none lives outside the project. Stopping a reply interrupts that reply's client only. A reply that fails after a stop was requested is recorded as stopped, because the SDK ends a reply interrupted during a tool call as an error without an aborted-stream reason.
- Use the selected project’s records for agent reads. Preserve exact text, identifiers and media when requested. Offer detail reads where an overview would be too large for one response. A resource name includes its actual loader path within the resource catalog. Distinguish missing records, unavailable services and empty results.
- Keep application errors distinct from process diagnostics. Report the operation and relevant project details to the caller. Operational logs identify the action and outcome without copying payloads or credentials.
