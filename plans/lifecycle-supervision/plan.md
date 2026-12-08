# Slice plan

Feature branch `feature/lifecycle-supervision/main`. Spec: `spec.md`.

## Slice 1: start, status and stop for one run

`start`, `status` and `stop` for a single run against a fake `clo` built from the spike fixtures. Covers R1 (without the intake gate), R2, R3, R4, R6 and R7. Includes the run record, the detached supervisor, the target lock and stop cleanup. Adds the `trellis` console script and the thin Typer CLI.

## Tentative later work

- Slice 2: halt classification (R5), restart (R8), and the contract test against the real `clo`.
- Slice 3: reattach and follow (R9), stale-lock handling, and the scaffold-check guard in start.
