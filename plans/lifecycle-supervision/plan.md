# Slice plan

Feature branch `feature/lifecycle-supervision/main`. Spec: `spec.md`.

## Slice 1: start, status and stop for one run (merged, PR 9)

Delivered the run record, detached supervisor, target lock, stop cleanup and the Typer CLI. Review findings deferred from it, to be taken in slice 3:

- `stop` can SIGKILL a recycled pid when a recorded pid is stale: verify the process identity before signalling.
- A crash between creating the lock and writing the run id leaves an empty lock that `start` refuses and `stop` cannot clear.
- A malformed run record raises a pydantic error instead of a `TrellisError`, so the CLI would show a traceback.
- `stop` fails with a clear `CleanupError` when the run branch has uncommitted changes; a retry works.

## Slice 2: halt classification, restart, and the real-`clo` contract test

Covers spec R5 and R8 and the contract test in the constraints. Outcome: a halted run records the original halt code and message and a `retryable`, `needs-operator` or `unclassified` class; `restart` starts a new linked run after a `halted` or `stopped` run and never retries automatically; and one skipped-when-absent test runs the real `clo` against a copy of `invoice-extractor` with an unreachable endpoint and checks the real halt maps to `retryable`.

## Slice 3: reattach, stale locks and hardening

Covers spec R9, the scaffold-check guard in `start`, stale-lock reporting and clearing on `start`, and the slice 1 findings listed above.
