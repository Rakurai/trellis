# Architecture

This document owns approved engineering structure and constraints. Unresolved questions are listed last and are not approved design.

## Code ownership

Minimize the code Trellis must maintain across implementation, testing and upgrades. Use a suitable existing capability from the platform, standard library, sibling engine or an established maintained package, including a new dependency when it reduces that burden. Compare the integration work with the full cost of owning the equivalent behavior and its edge cases. Dependency count alone carries no architectural weight.

## Stack and process shape

- Frontend: React, TypeScript, Vite, Material UI, React Router and TanStack Query. Prefer existing packages for conversation and UI over custom implementations.
- Backend: Python with FastAPI and Pydantic, serving the API and the built frontend on loopback only. The Studio Agent uses the Python Claude Agent SDK behind this backend.
- Engines: Optimus performs iterative optimization, comfy-opt executes and evaluates workflows, and ComfyUI owns its render queue. They are sibling projects. Trellis consumes their contracts. Each sibling owns changes to its contract.

## Interface

- REST carries commands. Pydantic models own wire shapes, and TypeScript API types are generated from the OpenAPI document and never hand-written.
- One project-wide server-sent-event stream carries scoped changes to attempts, results, drafts, integrations and replies. After a reconnect, a client converges on current durable state even when an event occurred between fetching a snapshot and establishing the stream.
- Persisted conversation turns restore without replaying tokens. Each active thread streams independently.
- Transient UI state stays local to components. The server exposes repository-backed state to the UI through TanStack Query.

## Repository layout

The Python package is `src/trellis_studio/` and its tests are in `tests/`, managed by `uv` from the root `pyproject.toml`. The frontend is in `web/`, managed by npm. The backend's OpenAPI document is committed as `web/openapi.json`, and the TypeScript API types are generated from it. The backend serves the built frontend from `web/dist`. The studio binds only to `127.0.0.1` and refuses requests whose client address or `Host` header is not loopback.

## Demo session

`make studio-demo` serves a browser-only demo on loopback, at the address it prints (`STUDIO_DEMO_PORT` picks the port, default 5199); stop it with Ctrl-C or by terminating `make`. The explicit entry `web/demo.html` renders the real `App` with the Studio test boundaries wired in memory: a typed API client over `fakeStudio`, an iteration source, a project directory of named projects and a Main presentation. The regular entry, build and backend are independent and never fall back to it. The demo has no backend, no `/api` proxy and no media URL but `data:`.

Projects, conversations and the recorded location live in the tab's `sessionStorage`, so a refresh returns to the same place. **Reset demo** restores the starting examples and closes the open project. The Main presentation is the explicit seam `App` takes as `main`, like `projects` and `iterations`: it names Main's working place Main, supplies its workbench and an example description for the composer, and moves raw record counts and evaluation vocabulary behind disclosures. Left out, the ordinary Integration workspace is unchanged, and nothing else branches on the demo. The workbench prepares a draft per project, kept in the session as each edit is made: the scripted agent drafts from a description that names Composition, Palette and Texture and otherwise asks a question, a supplied workflow file prepares the same draft, and each role chooses among local `data:` pictures. A step outside the demo's small catalog is reported as a missing resource and never replaced. Simulated: the retained "Rain study" result and its picture, the scripted conversation reply, the draft, its pictures and the project list. Unavailable and refused in the demo: running, approval, uploaded references and acceptance.

## One project and one writer

For MVP2 the Optimus CLI is Studio’s only interface to workflow operations and project history. Optimus owns project initialization, workflow versions, iteration identity and ancestry, operation status, durable evidence links and every Main update. Studio neither writes project history nor reconstructs it from Git or a second results database. Reopen the same project from the CLI or Studio. External browsing leaves the source untouched. Starting a project from an external selection requires a separate writable destination.

Studio retains only its drafts, reference attachments, authorization records, conversations and navigation or recovery state. Keep stable producer identities in these records. A thread name, ordinal, file path or latest branch tip cannot substitute for a selected iteration. Browsing requires no chat, Studio marker or synthetic approval. Use only the current producer contract. Report an unavailable operation directly.

## Preparation and execution

1. Capture the selected subject, requested change and constraints. A person supplies the decision directly. During search the Optimus planner records its decision before edit authority is granted. Planning and editing may share an SDK conversation.
2. Ask Optimus to prepare a candidate independently of execution. The same editing operations serve direct work and search. The editor may ask for clarification. Show actual differences and outstanding inputs before approval. An unresolved intention cannot execute.
3. Through Optimus, comfy-opt discovers installed capabilities, inspects controls and dependencies, creates and modifies workflows, validates graph integrity, bindings and resources, executes through ComfyUI and measures retained outputs. A structural change may affect several nodes, slots and controls together. Studio presents those effects without implementing graph transformations or inferring seed locations.
4. Record the authorized operation and its identity before submission. Optimus verifies independent authority, scope, cost, exact candidate and expected base. The plugin retains resolved inputs, status and artifacts under that identity even when measurement never runs. Optimus records the iteration and its actual starting point. Measurement is independently callable. Search alone interprets measurements for its next decision and pauses a decision that needs missing evidence.

## Publication and recovery

Publication is separate from execution. On empty Main or in Integration, send explicit acceptance of the selected result. On established Main, a directed execution can carry advance authorization for publication on success. Optimus verifies the exact retained result, reviewed evidence and expected Main before publishing once. Publication never edits or renders. A stale base or unsafe write preserves the result and Main. Show the discrepancy for renewed review. A declined Integration retains its history.

On reconnect, query the operation and publication outcome through the CLI before offering further execution. Preserve uncertain submissions until resolved. An approved operation can continue with Studio offline. Reconcile completed work before acting on interruption. A repeated request must recover its existing result, including a publication that succeeded before the response was lost.

## Display and conversation

Compare against the recorded starting version independently of chronological order. Preserve producer identities through repairs and show unresolved origins and unavailable media explicitly. Read the selected artifact only. A missing image or unsupported measurement leaves other attributable evidence visible.

Restore the last valid location and selected card after reopening. A failed project open explains the problem without silently opening a different project. A message keeps the subject it had when sent. Forks have independent conversations with the source prefix through the recorded position and a divider. The first reply uses a fresh session. Preserve partial replies and distinguish an unavailable agent from an empty conversation.

## Execution isolation

Before enabling simultaneous attempts, verify they cannot alter each other's checkout, history, artifacts or cancellation. The mechanism that delivers this is open: a linked worktree still shares Git state with its repository, so execution work must establish which arrangement, together with Optimus's own isolation, meets the requirement. Trellis does not assume exclusive GPU access.

## Studio Agent

The operator can prepare the same action directly or through a brief goal conversation. The agent can assemble scoped tool arguments. Only the operator can authorize an execution or a change to Main. The agent uses scoped project reads and draft operations only. Keep shell, filesystem and Git tools outside the agent session. Browsing must work without creating an agent session.

- Use the selected project’s records for agent reads. Preserve exact text, identifiers and media when requested. Offer detail reads where an overview would be too large for one response. A resource name includes its actual loader path within the resource catalog. Distinguish missing records, unavailable services and empty results.
- Keep application errors distinct from process diagnostics. Report the operation and relevant project details to the caller. Operational logs identify the action and outcome without copying payloads or credentials.
