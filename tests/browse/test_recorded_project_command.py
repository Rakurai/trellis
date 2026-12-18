"""The command line the browser specs build their recorded projects with.

The scenario's records, pictures and API outcomes are covered by the recorded-comparison tests and the browser specs.
This checks only what they cannot: `python tests/recorded_support.py build|advance|clone` runs as the end-to-end helper
runs it, in directories the test owns, and prints the JSON fields that helper reads. No browser, engine or model.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from conftest import git
from recorded_support import BRANCH, LATER_BRANCH

COMMAND = Path(__file__).resolve().parents[1] / "recorded_support.py"


def _run(*arguments: str | Path) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, str(COMMAND), *map(str, arguments)], capture_output=True, text=True, check=True, env=os.environ
    )
    printed: dict[str, Any] = json.loads(done.stdout)
    return printed


def test_build_advance_and_clone_run_in_a_directory_and_print_what_the_browser_helper_reads(tmp_path: Path) -> None:
    built = _run("build", tmp_path / "lighthouse")
    path = Path(built["path"])

    assert built["branch"] == BRANCH and built["later"]["branch"] == LATER_BRANCH
    assert git(path, "rev-parse", BRANCH) == built["commits"]["exp-006"]
    assert git(path, "rev-parse", LATER_BRANCH) == built["later"]["commit"]

    advanced = _run("advance", path)
    assert git(path, "rev-parse", BRANCH) == advanced["commit"]

    cloned = _run("clone", path, tmp_path / "clone")
    assert git(Path(cloned["path"]), "rev-parse", cloned["branch"]) == advanced["commit"]
    assert not (Path(cloned["path"]) / "clo" / "output").exists()
