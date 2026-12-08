# Coding standards

These standards govern engineering decisions in Trellis: Python 3.12 or later, `uv`, a `src/` layout, Pydantic v2, Typer, ruff with a line length of 100, and mypy in strict mode with the pydantic plugin. Product scope and architectural boundaries are owned by `docs/intent.md` and `docs/architecture.md`; do not change them as an engineering convention.

## Calling optimus, comfy-opt and ComfyUI

Reach each external tool through exactly one module that owns its invocation and its output shapes: one for `clo`, one for the `comfy-opt` CLI, one for ComfyUI's HTTP lifecycle and health endpoints. Callers see Trellis types, never raw stdout, argv lists or HTTP payloads. Without this, a change in a sibling tool's output reaches every caller.

Do not import `clo` or `comfy_opt` Python code. The sibling tools are executables found on `PATH`, and optimus's wire schemas are frozen contracts, so a Python import would couple Trellis to internals that the contract deliberately leaves out.

Parse each tool's output with a Pydantic model at the receiving boundary. Ignore unknown extra keys, since a sibling may add fields, but reject a missing or mistyped required field as a contract violation that names the tool and the field. Do not substitute a default for a missing field or skip a malformed item; that turns a broken contract into plausible data. Treat git commit trailers the same way: a commit without the expected `CLO-Outcome` trailer is a violation, not an unknown outcome.

Check the installed `clo` and `comfy-opt` versions against the declared supported range at startup and fail with the mismatch named; do not discover an incompatibility from a parse error mid-run.

Give every subprocess call an explicit timeout and an argv list; never build a shell string. Capture its output once at this boundary.

## Types and closed vocabularies

Declare each Trellis-owned closed vocabulary once, for example the experiment states `pending | running | halted | done`, and import it everywhere. Mirror an optimus vocabulary such as the outcome `success | revise | abandoned` in one declaration that names its source; do not add members of your own to it. Values that cross a seam are immutable Pydantic models (`frozen=True`) or discriminated unions; use a discriminated state instead of a set of optional fields whose valid combinations form a hidden state machine.

Public functions are fully typed. Keep a `# type: ignore` or ruff suppression scoped to the line, with its reason. Do not loosen the mypy configuration or exempt a module to get a check passing; report the conflict instead.

## Failures, absence and cancellation

Keep three outcomes distinct in each owning module: failure, absence and cancellation. An experiment target with no chain branch is absence; a failed `git` call is a failure; the engineer's interrupt is cancellation. Returning an empty result for a failed read makes an unavailable repository look empty.

Classify a chain halt by the action it needs from the operator, not by optimus's halt types. `retryable` (endpoint unreachable, timeout, ComfyUI down) may be retried by the operation that understands the dependency's reliability. `needs-operator` (auth, a wrong setting, a role that cannot proceed) is surfaced with the setting that is wrong. Map optimus's `TransientHalt | RoleHalt` payloads onto these in one place. If a halt fits neither, surface it as `unclassified`. Do not guess and retry.

Validate required process configuration at startup and name the missing or malformed setting. Do not read a credential from a tracked file. Take credentials from the environment or the machine's credential store.

## Processes and state

The core is synchronous; asyncio is allowed only at the HTTP edge, and blocking work called from it runs off the event loop. The CLI and the HTTP API are thin: each command or route validates its input and calls one application operation, and carries no lifecycle logic of its own. Derive API response schemas from the same Pydantic models the CLI emits. Bind the API to loopback only and refuse any other address. Every process Trellis spawns has one owner that observes its exit, failure and cancellation, starts it in its own process group, and terminates it on every exit path, including an interrupt. A ComfyUI that Trellis started is stopped by Trellis; an attached one is left running.

The ComfyUI queue lock is taken and released by one owner, is released on a crash, and detects a stale holder rather than blocking forever.

Derive lifecycle state from git and optimus outputs on each read. Do not keep a manually synchronized copy; it disagrees as soon as one update path misses a write. Anything Trellis must persist beyond that is a small run record with one writer.

## Trusted content

Treat `goal.trusted.yaml` and everything resolved from it as opaque in Trellis's own logic. Trellis may create, locate and check the presence of the sidecar, and a front end may show or edit it for the local operator by reading and writing the file directly. Its values never enter Trellis logs, run records, reports, error messages, commits or frontier-tier configuration. Endpoint-tier assignment is keyed by role identity, never by inspecting content.

## Logging

Record the start, failure and completion of an operation once, at the boundary that owns it, with identifiers, outcome and duration. Keep prompts, goals, model answers and trusted content out of operational logs. Captured subprocess output that might contain such content stays in the experiment target's ignored output directory and is not copied into Trellis logs or error text.

## Dependencies and layout

Use the `uv` lockfile and `pyproject.toml`. Before adding a dependency, check whether the standard library or an existing dependency already covers the need. Keep modules cohesive and named for what they own. Comment only where removing the comment would leave a competent reader with a wrong conclusion the code cannot correct. Remove a superseded path in the same change that replaces it.
