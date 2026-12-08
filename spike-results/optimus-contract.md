# Optimus contract, spike A findings

Run 2026-12-08 against optimus at its working tree (`clo` package version 0.1.0), using a temporary git copy of `examples/invoice-extractor`. No real LLM calls: `OPENAI_BASE_URL` pointed at a closed local port with dummy credentials. Fixtures are in `fixtures/`; each has `.cmd`, `.stdout`, `.stderr` and `.exit`. All evidence below is **observed** unless marked otherwise.

## Answers

### 1. Machine-readable output

Every chain command (`optimize`, `status`, `history`, `show`, `scaffold-check`, `apply`, `evaluate`) accepts `-o json` (`--output json`), so the `--json` request in the ledger is largely covered already.

- `scaffold-check -o json` prints `{"valid": true, "errors": []}` on stdout, exit 0. (`scaffold-check-nosecret`)
- `status -o json` prints an object with `run_id`, `status`, `branch`, `total_experiments`, `best_experiment`, `best_metrics`, `iterations_remaining`, `stall_count`. (`status-halted`)
- `history -o json` prints a JSON array, `[]` for a chain with no experiments. (`history-halted`)
- Errors are one JSON object on **stderr**, `{"code": ..., "message": ..., "details": null}`, with exit 1; stdout is empty. Example: `NO_EXPERIMENTS` on a target with no run branch. (`status-fresh`, `history-fresh`, `show-missing`)
- `optimize -o json` writes progress as JSON lines on **stderr** (`run_id`, `experiment_id`, `phase`, `message`; phases seen: `start`, `baseline`, `halt`) and leaves stdout empty on a halt. Library warnings (an `ExperimentalWarning` from the skills package) also land on stderr as non-JSON lines, so a consumer must parse line by line and skip lines that are not JSON.
- Not observed: a successful `optimize` result, `show` on a real experiment, and non-empty `history`. These need a real chain (see Limitations).

Gaps found:
- **`status` cannot distinguish a halted chain from a running one.** After a halt, `status` reports `"status": "running"`, `"run_id": ""` and 20 iterations remaining. Trellis cannot derive `halted` from `status` alone.
- Fields named in the roadmap (progress during a run) exist only as the stderr event lines.

### 2. How a halt appears

- Exit code **2**. (`optimize-unreachable`)
- Stderr's last line is the error object `{"code": "transient_halt", "message": ..., "details": null}`. The code comes from the halt type: `transient_halt`, `role_halt` or `observer_halt` (from `optimize_cmd.py`, derived, not observed for the last two). Immediately before it is a progress event with `phase: "halt"`.
- Git: a branch `clo/experiments/<run-id>` exists with one commit, `clo: start run <run-id>`, and no experiment commit. No halt marker is committed.
- Files: `clo/output/<run-id>/baseline/runner_output.json` holds the baseline runner output. The baseline evaluation ran without an LLM and scored `field_f1: 1.0`.
- With the endpoint unreachable the whole halt took about 20 seconds, after three retries.
- `clo/output/` is **not gitignored** in the example target and shows as untracked.

### 3. Non-interactive start and resume

No command prompted during any run. **Start** is non-interactive.

**Resume does not exist.** Running `optimize` again after a halt creates a new run and a new branch, leaving the halted branch as it was. (`optimize-rerun-after-halt`) Passing `--run-id` with an existing id did not create a new branch and ran to the same halt. (`optimize-same-run-id`) Whether that continues the earlier run's history could not be shown, because the earlier run had no experiments.

### 4. Stop and resume mid-iteration

- **SIGTERM** ends the process with exit 143 and no output beyond the last progress line. It leaves the target's main worktree **checked out on the run branch** and an orphan git worktree at `.clo-worktrees/wt-<run-id>-exp-001`. `status` then reports `running`. The next `optimize` ran normally and the orphan worktree was gone afterward. (`sigterm-during-halt-retry`, `status-after-sigterm`, `optimize-after-sigterm`)
- **SIGINT** ends the process with exit 130 within 0.1 seconds, with no commit and the main worktree again left on the run branch. (`sigint-python`) SIGINT sent from a non-interactive shell background job had no effect because the shell ignores it for background jobs; those captures are invalid and were discarded. Use a process group or a direct `os.kill`.
- Neither signal produces a halt record, a marker commit or a clean shutdown. The next run does not resume the interrupted run.
- Optimus issues #53 and #54: **#53** adds an iteration-observer seam and is not about stop or resume. **#54** adds a `cancel_event` on `RunConfig` and a `CompletionReason`, which is a Python API only; no CLI flag or signal handler uses it. Neither covers external supervision from outside the process.

### 5. Version and output directory

- `clo --version` does not exist (`No such option: --version`, exit 2). The package version is available through `importlib.metadata` in clo's own Python environment (`0.1.0`).
- Output lives at `<target>/clo/output/<run-id>/` and is not ignored by the example's git configuration.

### 6. Two concurrent `optimize` runs on one repository

They interfere. In one trial, the first run died with exit 1 on a git error (`.clo-worktrees/... is not a working tree`) while the second halted normally with exit 2, and the main worktree was left on a run branch. (`concurrent-a`, `concurrent-b`) Trellis must allow only one `optimize` per target at a time.

### 7. Reporting visible adapters

`clo` has no command that lists adapters. Optimus discovers them through `importlib.metadata.entry_points(group="clo.platforms")` and a missing entry point raises `AdapterLoadError` naming the group (derived from `registry.py`). A guard that `clo` can see `comfy-opt` must therefore run Python inside `clo`'s own environment, or use a new command.

## Effect on the ledger

| Ledger request | Result |
| --- | --- |
| `--json` status, progress and halt | Mostly covered. Replace with a narrower request: `status` should report a halted chain and populate `run_id`. |
| Non-interactive start | Covered. Drop. |
| Resume | Does not exist. File: resume an existing run branch. |
| Stop semantics (#53, #54) | Not covered by either issue. File: handle SIGTERM and SIGINT by stopping cleanly, restoring the branch, removing the worktree and recording the stop. |
| `--version` on `clo` | Confirmed missing. File. |
| Adapter listing | New. Request a command, or use the in-environment check. |

Trellis must itself serialize runs per target and ignore `clo/output/` in the target's git configuration.

## Limitations

- No successful chain was run, so the `success`, `revise` and `abandoned` outcomes, `CLO-Outcome` trailers and `show` output are not captured. A real capped chain needs the engineer's authorization and a cost ceiling. Until then those fixtures are not available, and nothing here is derived to stand in for them.
- Halt types `role_halt` and `observer_halt` were not triggered; their codes come from reading `optimize_cmd.py`.
- The target was a temporary copy of the example, not a real ComfyUI target. Behavior under comfy-opt is for spike B.
