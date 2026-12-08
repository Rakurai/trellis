# Architecture

Architectural planning is incomplete. This document records the boundaries settled at setup and marks open design as open. Executable configuration owns mechanical facts such as dependencies and tool settings.

## Settled boundaries

- **Process and file boundaries, not imports.** Trellis never imports optimus or comfy-opt Python code. It calls `clo` (optimize, status, history, show) and the `comfy-opt` CLI (import, decompose, export, skills show) as subprocesses, and reads their results from git commits, `CLO-Outcome` trailers, the output directory, `goal.yaml` and `manifest.json`.
- **Frozen wire schemas.** Trellis consumes optimus's wire schemas as they are. Richer meaning is kept off-wire.
- **Git is the source of truth for chain content.** The experiment target is a git repository and each chain is a branch. Trellis derives lifecycle state from git and optimus outputs and does not keep a second copy of chain content. Best-experiment selection uses optimus's own derivation.
- **ComfyUI access.** Workflow execution stays behind comfy-opt's client facade. Trellis contacts ComfyUI directly only to start or attach, check health, and serialize queue access.
- **Trust is structural.** Trellis provisions the trusted sidecar and the endpoint tiers, with frontier roles on the frontier tier and evaluators on the local tier. Its own logic treats the sidecar as opaque. The operator may view and edit trusted content through a front end, and that content is never copied into frontier-tier configuration, Trellis logs or run records, or committed files.
- **Graphs stay in ComfyUI.** Trellis shows media, metrics, prose, the commit trail and textual diffs. It opens workflows in ComfyUI through `comfy-opt export`.
- **One application layer, two thin front ends.** The CLI and the HTTP API for the web GUI call the same operations and contain no logic of their own. The API's schema is derived from the same Pydantic models the CLI emits. A chain run is independent of its front ends: closing the CLI or the browser does not stop it.
- **Local-only API.** The HTTP API binds to loopback, refuses any other address, and has no authentication in version one because there is a single local operator.
- **Synchronous core.** Concurrency uses subprocesses and threads with explicit timeouts and process groups. The one exception is the `clo optimize` run and its supervisor, which have no timeout because an optimization run is long-lived; `stop` is the bound. Asyncio is permitted only at the HTTP edge.
- **Compatibility guard.** Trellis declares one supported version range for `clo` and one for `comfy-opt`, checks both at startup, and refuses an incompatible pair, naming the mismatch. Optimus discovers adapters through entry points, so `clo` and comfy-opt must be installed in one Python environment; the guard checks that `clo` can see the `comfy-opt` platform.
- **Platform-neutral lifecycle core.** Trellis is ComfyUI-only as a product, but the lifecycle and supervision code assumes nothing about ComfyUI. Contract and lifecycle tests run against optimus's `invoice-extractor` example and the fake tools. ComfyUI-specific code lives in the resource manager, intake and export.
- **Detached per-run supervisor.** A run is executed by a small supervisor process the CLI launches in its own session. It owns the `clo` process group and the run record, and it survives the CLI and the browser closing.
- **One run record per run.** Optimus's `status` cannot tell a halted chain from a running one, so Trellis keeps a small JSON record per run under `<target>/.trellis/runs/`, excluded through `.git/info/exclude`. It holds identifiers, pids, times, exit code, the halt code and class, and the stop reason, never trusted content and never `clo`'s message text; `reason` is a fixed Trellis phrase. `status` and `follow` read `clo`'s message from the captured stderr when reporting and show it to the local operator only. Scaffold-check refusals name check identifiers or counts, not `clo`'s text. Chain content still comes only from git and optimus outputs. There is no database.
- **One run per target.** A lock in the target blocks a second start, because concurrent `optimize` runs corrupt each other. A lock whose holder is gone is stale: `start` and `restart` report it, end any `clo` the lost supervisor left running, restore the target and clear it, and note this in the new run record. The lock is published already holding its run id, so a half-made lock is only the residue of a crash and is also stale.
- **Process identity.** A recorded pid is trusted only while the process holding it has the start time recorded with it. A pid held by another process reads as gone and is never signalled. A record that holds no start time is not signalled.
- **Intake never imports over chain history.** Importing into a target that already has chains is refused, because comfy-opt leaves re-decomposition of such a target undefined.
- **Scaffold check.** Trellis starts a chain only after `clo scaffold-check` passes and the engineer has confirmed the setup.
- **Sibling changes are additive and tracked.** Trellis asks the sibling repositories only for additive changes. Each request is owned by the sibling's tracker and recorded in the roadmap ledger.
- **No LLM calls from Trellis in version one.**
- **Single operator.** Resource management is a lock on the ComfyUI queue plus health checks, not a scheduler.

## Open design

- The GUI's frontend framework and how the API serves it.
- Whether a database is justified once cross-chain scheduling exists.
- The machine-readable surfaces needed from optimus and comfy-opt. The integration-contract spike produces the evidence.
