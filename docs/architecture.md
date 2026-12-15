# Architecture

This document owns approved engineering structure and constraints. Unresolved questions are listed last and are not approved design.

## Code ownership

Minimize the code Trellis must maintain across implementation, testing and upgrades. Use a suitable existing capability from the platform, standard library, sibling engine or an established maintained package, including a new dependency when it reduces that burden. Compare the integration work with the full cost of owning the equivalent behavior and its edge cases. Dependency count alone carries no architectural weight.

Trellis owns studio-specific decisions such as which proposal the operator approved, which conversation position belongs to a fork, and which evidence qualifies a revision for Main. Implement the integration needed to express those decisions through the providers' public interfaces. For example, Git supplies ancestry, the Claude Agent SDK supplies agent sessions, and Trellis associates a result in that ancestry with its conversation position. Extend a provider only for a concrete requirement its existing capability cannot meet.

## Stack and process shape

- Frontend: React, TypeScript, Vite, Material UI, assistant-ui primitives with ExternalStoreRuntime, React Router and TanStack Query. Prefer existing packages for conversation and UI over custom implementations.
- Backend: Python with FastAPI and Pydantic, serving a loopback-only API and the built frontend. The Studio Agent uses the Python Claude Agent SDK behind this backend.
- Engines: Optimus performs iterative optimization, comfy-opt executes and evaluates workflows, and ComfyUI owns its render queue. They are sibling projects. Trellis consumes their contracts. It does not change them, and raises needed upstream changes with the sibling as requests.

## Interface

- REST carries commands. Pydantic models own wire shapes, and TypeScript API types are generated from the OpenAPI document and never hand-written.
- One project-wide server-sent-event stream carries scoped changes to attempts, results, drafts, integrations and replies. After a reconnect, a client converges on current durable state even when an event occurred between fetching a snapshot and establishing the stream.
- Persisted conversation turns restore without replaying tokens. Each active thread streams independently.
- Transient UI state stays local to components. The server exposes repository-backed state to the UI through TanStack Query.

## Identity and lineage

- A result is identified independently of branch names, attempt numbering and Optimus experiment numbers, which are scoped to a run. A result reference identifies its attempt as well as its iteration, and resolves to the same result after rename and reopen.
- Each branchable result, including Main revisions, records a conversation position. A message records its subject when sent.
- A launch records the proposal commit it was approved against. Approval is idempotent per displayed proposal version.
- Accepting into Main is idempotent and checks the Main base it was reviewed against.

## Repository layout

The Python package is `src/trellis_studio/` and its tests are in `tests/`, managed by `uv` from the root `pyproject.toml`. The frontend is in `web/`, managed by npm. The backend's OpenAPI document is committed as `web/openapi.json`, and the TypeScript API types are generated from it. The backend serves the built frontend from `web/dist`. The studio binds only to `127.0.0.1` and refuses requests whose client address or `Host` header is not loopback.

## Storage and recovery

- A Trellis project is a Git repository root that holds the committed marker file `trellis-project.json`, a JSON object with an integer `format` (currently `1`). Creation makes a repository on branch `main` whose initial commit contains only the marker, committed under a fixed Trellis identity and independent of the user's hooks, signing and default-branch settings. Creation refuses any existing directory that holds entries and changes nothing in it. A running studio holds an advisory file lock, `.git/trellis-studio.lock`, on the project it has open, taken through the `filelock` package and released by the operating system when the process ends, so a crashed studio never blocks reopening. The lock sits inside the Git directory so it is never committed and never appears in the working tree. Opening a directory changes neither history nor committed files, and a refused open changes nothing.
- The project root is the Git repository root. Optimus records experiment history in committed files and the Git tree. Trellis reads that history and records studio decisions such as approvals and accepted revisions in the same repository. Reference and output media, conversation history, fork positions, execution evidence and the last workspace location are project-local durable files outside Git versioning. Caches are rebuildable. There is no database service. The one exception to project-local state is a small per-user record of the last open project, `~/.trellis/last-project.json` (a JSON object with integer `format` 1 and the project's absolute `path`), which lets the studio find a project before it can read that project's files. The studio replaces it atomically after each successful open or creation. A missing, unreadable or malformed record means no project is recorded and is logged, not shown. A record that cannot be written is logged and never stops a project opening. The home directory comes from the environment, so tests redirect it.
- Startup chooses the project once: a path given on the command line (`trellis-studio [PROJECT_PATH] [--port N]`, resolved against the working directory) takes precedence, otherwise the recorded project. A project that fails to open is reported on the studio view with its failure kind and message and is never presented as empty. A failed given path does not fall back to the record, and a failed open leaves the record unchanged.
- The last viewed location is `.git/trellis-studio/location.json` (`format` 1 and a `location` identifier), written atomically when the operator views a location. It sits inside the Git directory, so it is never versioned and never appears in the working tree. A missing or unusable file means the default location, Integration. Opening a project requires the marker in the commit at `HEAD`, so a creation interrupted before the marker commit is refused as not a Trellis project and left alone.
- Each workspace location has a stable path address, `/integration` for Integration. The root address redirects to the stored location. The backend decides which locations exist, and an address naming one that does not is explained in words and never recorded.
- Proposal versions are commits on the dedicated ref `refs/trellis/proposal/integration`, a line of history that starts at its first version and shares nothing with Main or the project's branches. A save writes blobs, a tree and a commit with Git plumbing, and moves the ref only if it still holds the commit the save read. It never touches the working tree, the index or the checked-out branch. A proposal is not a Main revision, so no branch holds it, and a refused save cannot disturb the working tree. The ref keeps its commits reachable, and an execution reads a version by its commit identifier. One local operator's repository directory is the unit of recovery, so a plain clone or push does not carry the ref unless it is named.
- The Integration thread is kept under `.git/trellis-studio/threads/integration/` as a thread record (the Trellis-generated agent session id and whether the session was established) and an append-only turn log, with each reference's media and metadata under `references/<id>/` and the agent's state under `agent/`. The turn log, not the SDK transcript, is the history of record. A reply with no end record and no live task is shown as partial, so a crash and a graceful shutdown recover the same way, and reopening renders from the log without starting the agent. The next message resumes the session by id. A shutdown waits for an operation the agent has under way, so its version and its thread note are both stored.
- Referenced commits, artifacts and evidence are retained in the project before an execution target is released. A missing artifact has a distinct unavailable state.
- An approved execution has a lifetime independent of the Trellis server. Optimus can progress and finish while Trellis is offline, without calling back into it. On startup Trellis reads repository evidence and reconnects to any active execution. After an actual execution interruption, completed work is reconciled from durable evidence and halted state is verified before recovery actions are offered. Recovery acts only on processes and checkouts the attempt owns.

## Execution isolation

Simultaneous attempts cannot alter each other's checkout, history, artifacts or cancellation. The mechanism that delivers this is open: a linked worktree still shares Git state with its repository, so execution work must establish which arrangement, together with Optimus's own isolation, meets the requirement. A branch has at most one active attempt. ComfyUI schedules renders, and Trellis does not assume exclusive GPU access.

## Studio Agent and trust

- General shell, filesystem and Git tools are disabled for the agent. Reads and draft writes go through Trellis operations, and permissions are validated at the operation boundary.
- The agent reads the project's references and the proposal versions and drafts versioned run configs in its current branch. The Integration thread can also draft the initial baseline while Main is empty, or edit the open integration. Launching, pausing, resuming, stopping, revalidating, accepting and declining are user actions only, and the draft operation is the only write made on the agent's behalf.
- The agent runs with no built-in tools, an in-process tool server of Trellis operations only with an explicit allow-list, `permission_mode="dontAsk"`, no setting sources or skills, verbatim prompts, a registered stderr callback and a minimal environment, and a pre-tool hook denies every other tool by name and logs names only. The SDK version is pinned. Each project sets the agent's `CLAUDE_CONFIG_DIR` inside `.git/trellis-studio/`, so no session state lives outside the project. Stopping a reply interrupts that reply's client only. A reply that fails after a stop was requested is recorded as stopped, because the SDK ends a reply interrupted during a tool call as an error without an aborted-stream reason. Provider and runner error text can echo content and is classified before display, never shown or logged raw.
- Trusted-content handling follows comfy-opt's boundary across agent tools, chat, session persistence, errors and logs. Frontier-tier tools see permitted handles, workflow representations and scrubbed observations.

## Verification boundaries

Routine tests exercise real application routes and real Git behavior, with external execution (Optimus, comfy-opt, ComfyUI) and agent calls substituted at their boundaries. Vitest, React Testing Library and Playwright cover the frontend where appropriate. A real render or paid-endpoint smoke test needs specific operator authorization.

## Unresolved planning dependencies

Each item needs verification against the sibling versions chosen for implementation. Approved studio behavior holds when an upstream capability needs work.

- Baseline execution: Trellis runs the baseline as `clo evaluate` through the comfy-opt adapter, with no optimization loop and no iteration count. It binds references as goal-spec state in the project repository, which is also the experiment target, and reads a comfy-opt-owned output directory, run identifier, per-output manifest and atomically written status file, so a restarted Trellis recovers the result without launching again. The approval declares the seeds. The agent drafts UI-format workflows, the only format comfy-opt imports. comfy-opt has no pass or fail: it supplies continuous per-axis scores and per-element detections, and Trellis applies the thresholds. A missing output or a check without evidence is unverified and is not a failure. The manifest's exact shape is unsettled until the sibling implements it.
- Isolated execution: whether the selected Optimus interface supports isolated execution, progress and budget accounting. Known so far: it switches the target checkout to a run branch and uses per-iteration worktrees, its Python interface exposes iteration observers and boundary cancellation, cancellation terminates the run, and abandoned iterations have separate accounting. True resume and disclosure of baseline, replica and abandoned-work costs in the approved budget are unestablished.
- Qualification evidence: what the adapter can supply for qualification and revalidation. The planned manifest carries per-output scores, check results and the evaluation version, but until comfy-opt's redaction feature lands it holds numeric evidence only. Questions include partial-batch behavior and access to retained outputs. Aggregates alone cannot prove per-output thresholds.
- Agent diagnostics and input paths: which tool projections and trusted-entry flows are safe before project-wide and installed-resource reads are enabled. The trusted-entry feature settles this. Raw runner errors can contain sensitive content.
- Whether to support a persistent image collection remains a product decision.
