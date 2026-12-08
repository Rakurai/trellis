"""Fake `clo optimize -o json`, replaying the real stderr captured in spike-results/fixtures.

Scenario comes from FAKE_CLO_SCENARIO:
- sleep: emit progress up to the baseline event and the library warning, then wait. SIGTERM
  kills it (exit 143) and leaves the branch and orphan worktree, as the real tool does.
- ignore-term: as sleep, but SIGTERM is ignored so only SIGKILL ends it.
- halt: replay the whole captured halt (fixture optimize-unreachable) and exit 2.
- done: emit the start and baseline events and exit 0. The real success output was not
  captured by the spike, so only the exit code is claimed here.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

FIXTURE = "optimize-unreachable.stderr"
GIT_ID = ["-c", "user.name=fake-clo", "-c", "user.email=fake-clo@example.invalid"]


def git(*args: str) -> None:
    subprocess.run(["git", *GIT_ID, *args], check=True, capture_output=True, timeout=30)


def main() -> int:
    if sys.argv[1:] != ["optimize", "-o", "json"]:
        sys.stderr.write(f"fake clo: unexpected arguments {sys.argv[1:]}\n")
        return 64
    scenario = os.environ.get("FAKE_CLO_SCENARIO", "sleep")
    lines = (Path(os.environ["FAKE_CLO_FIXTURES"]) / FIXTURE).read_text().splitlines()
    # The real id has second resolution; the pid suffix keeps two quick runs distinct.
    run_id = "run-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
    lines = [re.sub(r"run-\d{8}-\d{6}", run_id, line) for line in lines]
    halt_at = next(i for i, line in enumerate(lines) if '"phase":"halt"' in line)
    baseline_at = next(i for i, line in enumerate(lines) if '"phase":"baseline"' in line)

    def emit(chunk: list[str]) -> None:
        for line in chunk:
            sys.stderr.write(line + "\n")
            sys.stderr.flush()

    git("checkout", "-b", f"clo/experiments/{run_id}")
    git("commit", "--allow-empty", "-m", f"clo: start run {run_id}")

    if scenario == "done":
        emit(lines[: baseline_at + 1])
        return 0
    if scenario == "halt":
        emit(lines)
        return 2

    emit(lines[: baseline_at + 1])
    git("worktree", "add", "--detach", f".clo-worktrees/wt-{run_id}-exp-001")
    emit(lines[baseline_at + 1 : halt_at])
    child = subprocess.Popen(["sleep", "300"])
    pidfile = os.environ.get("FAKE_CLO_CHILD_PIDFILE")
    if pidfile:
        Path(pidfile).write_text(str(child.pid))
    if scenario == "ignore-term":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    time.sleep(300)
    return 0


if __name__ == "__main__":
    sys.exit(main())
