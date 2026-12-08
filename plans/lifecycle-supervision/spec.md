# Single-chain lifecycle and supervision

Source: feature 2 of `docs/roadmap.md`, with design decisions approved in project and feature planning on 2026-12-08. There is no Jira story. Feature branch `feature/lifecycle-supervision/main`, cut from `main` at `bbcfad6`. Evidence: `spike-results/optimus-contract.md` and its fixtures.

## Outcome

An operator, through the CLI, can start one optimization run on an experiment target, leave it running after the CLI exits, see its state, stop it, and restart it after a halt. The same operations are what the web API will call later. Nothing here is ComfyUI-specific: the feature is developed against optimus and a fake `clo`.

## Requirements

- **R1 Start.** `start` launches a detached supervisor that runs `clo optimize -o json` in the target. It returns once the run record exists, not when the run ends. Start refuses when the target already has a live run (R6), when `clo scaffold-check` fails, or when the setup-confirmation gate from task intake has not been passed (checked once intake exists; until then the gate is a no-op). When the latest run left the target on its run branch (it halted or finished), `start` restores the target and records that run's `original_branch` as its own, as `restart` does.
- **R2 Run record.** Each run has a JSON record under `<target>/.trellis/runs/`, excluded through `.git/info/exclude`, holding the run id, branch, supervisor and `clo` pids, start and end times, `clo` exit code, the halt code and class, the stop reason, and the previous run when the run is a restart. It never holds trusted content or `clo`'s message text: `reason` is a fixed Trellis phrase (`clo reported <code>`, `clo exited with code <n>`, `supervisor lost`).
- **R3 State.** State is one of `pending`, `running`, `halted`, `stopped`, `done`, derived from the run record, process liveness and git. A record that says `running` with no live supervisor reads as `halted`, class `unclassified`, reason "supervisor lost".
- **R4 Progress.** `status` reports the latest `clo` progress event (phase and message), parsed on each read line by line from the run's captured stderr, ignoring lines that are not JSON. The supervisor owns the pipe from `clo` and writes its stderr and stdout verbatim to files beside the run record; the record names no progress and holds no copy of it.
- **R5 Halt classification.** The final stderr error object maps through one function: `transient_halt` becomes `retryable`; `role_halt` and `observer_halt` become `needs-operator`; anything else becomes `unclassified`. The record keeps the original code, not the message. `status` and `follow` read the message from the run's captured stderr at report time and show it to the local operator only; no log, error text or record copies it, and a scaffold refusal names the failing check identifiers or their count, not `clo`'s text.
- **R6 One run per target.** A lock in the target blocks a second start. A lock whose process is gone is reported as stale before it is cleared.
- **R7 Stop.** `stop` sends SIGTERM to the `clo` process group, waits with a timeout, then SIGKILL. It then removes the orphan worktree, checks the target back out to its original branch, and records `stopped`. The cleanup is in one module so it can be dropped when optimus stops cleanly.
- **R8 Restart.** `restart` starts a new run after a `halted` or `stopped` one and links the records. There is no automatic retry.
- **R9 Detach and reattach.** The supervisor survives the CLI exiting. A later `status`, or `follow` of the progress events, works from the record and the captured output, with no connection to the original process.
- **R10 Done.** A run that exits 0 is `done`. Best-experiment reporting is left to the results feature.

## Constraints

- Process and file boundary only: no import of optimus code. Every subprocess has an explicit timeout, except the `clo optimize` run and its supervisor: an optimization run is long-lived, so `stop` is its bound.
- Synchronous core, with threads and process groups only.
- Platform-neutral: no ComfyUI assumptions.
- Tests run against a fake `clo` built from `spike-results/fixtures/`. One contract test runs the real `clo` against a copy of optimus's `invoice-extractor` with an unreachable endpoint, costs nothing, is skipped when `clo` is absent, and is not a `smoke` test.

## Out of scope

Automatic retry, results and winner selection, the web API and GUI, the resource manager, ComfyUI health, and any change to `../optimus`. The optimus requests this feature wants (status reports a halt, resume, clean stop, `--version`) stay `proposed` in the ledger; the workarounds here are removed when they land.
