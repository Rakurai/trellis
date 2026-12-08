# Run lifecycle model

This document owns the semantics of a Trellis run that the code does not make obvious. Exact shapes live in `src/trellis/models.py` and the tests.

## States

A run is `pending`, `running`, `halted`, `stopped` or `done`. The state is derived from the run record, the liveness of its supervisor and `clo` processes, and git, because `clo status` reports a halted chain as `running`. A record that says `pending` or `running` whose supervisor is gone reads as `halted`, class `unclassified`, reason "supervisor lost". Liveness checks a recorded start marker as well as the pid, so a recycled pid is never taken for the original process.

## Halts

A non-zero `clo` exit becomes `halted`. The halt code is the `code` field of the last JSON error object on `clo`'s captured stderr. One function maps it to a class by the action it needs: `transient_halt` is `retryable`; `role_halt` and `observer_halt` are `needs-operator`; anything else, or no error object, is `unclassified`. Version one never retries automatically. `restart` starts a new linked run on request.

## The run record and captured output

Each run has `<target>/.trellis/runs/<run-id>.json`, excluded through `.git/info/exclude`, with `<run-id>.stderr` and `<run-id>.stdout` beside it holding `clo`'s output verbatim. The record holds identifiers, pids and start markers, times, exit code, halt code and class, a fixed-phrase reason, the stop reason, the previous run, and a note when a stale lock was cleared. It holds no `clo` message text and no progress copy. `status` and `follow` read the message and progress from the capture files when reporting, for the local operator only.

## One writer, and stop

The supervisor is the only writer of the record while a run is live. `stop` creates `<run-id>.stop` before signalling and touches it at each phase, so a supervisor that sees it after `clo` exits writes nothing further; `stop` then writes `stopped`. `stop` never overwrites an outcome the supervisor already recorded, and `follow` treats a stop marker as in progress only while it is fresh. Stop sends SIGTERM to the `clo` process group, then SIGKILL, then removes the orphan worktree and checks the original branch out, refusing to discard uncommitted tracked changes. The cleanup is isolated in `cleanup.py` and goes away when optimus stops cleanly.

## The target lock

`<target>/.trellis/lock` is published already holding its run id, so an empty lock is only crash residue. A lock whose holder is gone is stale: `start` and `restart` end any `clo` the lost supervisor left, restore the target, clear the lock, and record that they did. A live holder refuses the start.

## Original branch

A halted or finished `clo` leaves the target on its run branch. A new run therefore takes the previous run's recorded original branch, restoring it first, so `stop` returns the operator to their own branch.

## Known gaps

The stale-lock clearing race and the exposure of `RunStatus.halt_message` through any future API are recorded in the roadmap's follow-ups.
