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
- **Synchronous core.** Concurrency uses subprocesses and threads with explicit timeouts and process groups. Asyncio is permitted only at the HTTP edge.
- **Compatibility guard.** Trellis declares one supported version range for `clo` and one for `comfy-opt`, checks both at startup, and refuses an incompatible pair, naming the mismatch. Optimus discovers adapters through entry points, so `clo` and comfy-opt must be installed in one Python environment; the guard checks that `clo` can see the `comfy-opt` platform.
- **Platform-neutral lifecycle core.** Trellis is ComfyUI-only as a product, but the lifecycle and supervision code assumes nothing about ComfyUI. Contract and lifecycle tests run against optimus's `invoice-extractor` example and the fake tools. ComfyUI-specific code lives in the resource manager, intake and export.
- **Intake never imports over chain history.** Importing into a target that already has chains is refused, because comfy-opt leaves re-decomposition of such a target undefined.
- **Scaffold check.** Trellis starts a chain only after `clo scaffold-check` passes and the engineer has confirmed the setup.
- **Sibling changes are additive and tracked.** Trellis asks the sibling repositories only for additive changes. Each request is owned by the sibling's tracker and recorded in the roadmap ledger.
- **No LLM calls from Trellis in version one.**
- **Single operator.** Resource management is a lock on the ComfyUI queue plus health checks, not a scheduler.

## Open design

- The supervisor's process model: a foreground process, a detached daemon, or tmux-style attach. Runs must survive their front ends, and the GUI depends on this being settled.
- The GUI's frontend framework and how the API serves it.
- Whether and where Trellis persists run records beyond git, and whether a database is justified once cross-chain scheduling exists.
- The machine-readable surfaces needed from optimus and comfy-opt. The integration-contract spike produces the evidence.
