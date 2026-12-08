# Working notes

Provisional design reasoning for slice 1 (issue 3). The spec owns requirements; this file records choices that workers need and the reasons behind them. Delete with the feature directory.

## Decision: captured stderr, not a progress copy

The supervisor must own the pipe from `clo` anyway, because it has to survive the CLI and later read the final error object for halt classification. It writes `clo`'s stderr and stdout verbatim to `<run-id>.stderr` and `<run-id>.stdout` under `<target>/.trellis/runs/`. `status` reads the tail of the stderr file and parses it with `trellis.clo.latest_progress`. A second, parsed copy would be state that can disagree with its source, which the code standards rule out. Captured output may carry trusted content, so it stays in the ignored directory and is never copied into logs, errors or the record. The stderr file is also what a later reattach follows.

## Module map

- `models.py`, `errors.py`, `state.py`, `cli.py`, `operations.py`, `clo.py`: interface skeleton committed in the design baseline. Signatures and docstrings are the contract; bodies raise `NotImplementedError` until the tasks land.
- `clo.py`: owns the `clo optimize -o json` argv, spawning it in its own session (so its pid is its process group id), and progress parsing. Nothing else names `clo` or its output.
- `runstore.py` (new): record path layout, atomic write (temp file plus `os.replace`), read, the `.git/info/exclude` entry, and the target lock.
- `cleanup.py` (new): the one module that undoes what a killed `clo` leaves behind: remove orphan `.clo-worktrees` entries with `git worktree remove --force` and `git worktree prune`, then check out the original branch. Drop it when optimus stops cleanly.
- `supervisor.py` (new): `python -m trellis.supervisor <target> <run-id>`.

## Run record layout

`<target>/.trellis/runs/<run-id>.json` is a `RunRecord`. `<run-id>.stderr` and `<run-id>.stdout` sit beside it. The lock is `<target>/.trellis/lock`, created with `O_EXCL`, containing only the run id; the holder's liveness comes from that run's record (`supervisor_pid`). Run ids are `YYYYMMDDTHHMMSS-<6 hex>` so they sort by start time; the Trellis run id is distinct from `clo`'s own run id, which appears only in progress events, and `run_branch` is `clo/experiments/<clo run id>` taken from the first progress event.

## Process model

- `start_run`: check the target is a git repository, take the lock (a held lock raises `LockHeldError` naming the run id and whether its supervisor is live), write the exclude entry, launch the supervisor with `subprocess.Popen([sys.executable, "-m", "trellis.supervisor", ...], start_new_session=True, stdin/stdout/stderr redirected away from the caller)`, then write the `pending` record carrying the supervisor pid. The supervisor waits for that record before doing anything else, so exactly one process writes at a time. A daemon thread calls `wait()` on the `Popen` so a long-lived caller, such as the web API, never accumulates zombies that look like live supervisors. Detached stdio matters: a supervisor holding the CLI's pipes keeps `trellis start` from returning to a caller that captures its output.
- Supervisor: read the record, spawn `clo` through `trellis.clo`, record `clo_pid` and `running`, copy the pipes to the capture files, set `run_branch` from the first progress event, wait for exit. On exit write `done` for code 0, otherwise `halted` with the exit code, class `unclassified` (classification is slice 2) and reason `clo exited with code <n>`. If `clo` cannot be spawned, record `halted`, `unclassified`, reason naming the missing `clo` executable, no exit code. Release the lock last.
- Stop protocol: the supervisor is the only writer of the record while a run is live. `stop_run` first creates `<run-id>.stop` (atomic, containing the reason), then signals the `clo` process group. On `clo` exit the supervisor checks for that file after `wait()` returns and, if present, writes nothing further and exits; `stop_run` then owns the record and writes `stopped`, `stop_reason` and `ended_at`. The marker is created before the signal, so the supervisor cannot miss it. When the supervisor is already gone (state derived as `halted`, "supervisor lost"), `stop_run` signals the recorded `clo_pid` group directly, then cleans up.
- Stop sequence: SIGTERM to the `clo` group, wait for the group to die up to `term_timeout`, SIGKILL the group, run `cleanup.restore_target`, write `stopped`, release the lock. A group that is already gone is not an error.
- Liveness is `os.kill(pid, 0)`. Zombie handling is the reaper thread above and the supervisor reaping `clo` itself.
- Every `git` and signal-wait call has an explicit timeout.

## Scope boundaries for slice 1

- A lock whose holder is gone is not cleared by `start`; it raises `LockHeldError` saying the holder is gone and that `trellis stop` clears it. Reporting and clearing stale locks on `start` is slice 3.
- Halt class is always `unclassified` for a non-zero `clo` exit until slice 2.
- Absence: `get_status` returns `None` for a target with no runs. The CLI says so and exits 0.
- POSIX process groups are assumed; "platform-neutral" means no ComfyUI assumption.
- The fake `clo` replays the stderr of the captured `optimize-unreachable` fixture, with the run id substituted. Success output was never captured by the spike, so the `done` scenario claims only exit code 0.

## Slice 2 design (issue 10)

- **Record fields.** `RunRecord` gains `halt_code` (the original `clo` code, None when `clo` wrote no error object) and `previous_run_id`. `reason` keeps holding the message: the `clo` error message for a classified halt, `clo exited with code <n>` when there is no error object, and the existing text for a missing executable. `RunStatus` gains `halt_code`, copied from the record; a "supervisor lost" halt has none.
- **Classification in `trellis.clo`.** `final_error(stderr_text)` returns the last line that parses as a JSON object with string `code` and `message` (`CloError`), else None; `classify_halt(code)` is the one mapping. The supervisor reads its own captured stderr file after the pipes drain and writes both onto the terminal record. The message is stored and shown as `clo` wrote it and is never logged or put in an exception text.
- **Restart restores first.** A halted `clo` leaves the target on its run branch, so `restart_run` calls `cleanup.restore_target` with the previous run's `original_branch` before launching, and the new run inherits that `original_branch`. Otherwise the new run would record the halted run branch as its original and `stop` would restore to it. `start_run` and `restart_run` share one private launch path that takes the original branch and the previous run id.
- **Refusal.** `RestartRefusedError` for no run, or a latest run whose derived state is `pending`, `running` or `done`; the message names the state. A `halted` run whose supervisor was lost still holds the lock, so restart raises `LockHeldError` and the operator runs `stop` first; clearing it from `start` and `restart` is slice 3.
- **Derived shapes.** `role_halt` and `observer_halt` in the fake `clo` are derived from `optimus/src/clo/cli/optimize_cmd.py` (code, message shape, exit 2), not captured. The `halt-no-error` scenario (exit 1, no error object) is invented to exercise the `unclassified` path.
- **Contract test.** `tests/test_clo_contract.py` copies `../optimus/examples/invoice-extractor` into a temporary git repository, removes `AZURE_AI_PROJECT_ENDPOINT` (Azure wins over the OpenAI-compatible settings), sets `OPENAI_BASE_URL` to a closed local port and dummy keys, and waits up to two minutes for the halt (about 20 seconds in the spike). Not marked `smoke`.
