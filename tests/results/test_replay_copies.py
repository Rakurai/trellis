"""Opt-in replay of retained standalone results on disposable copies (slice #239, S2.1 and S2.3).

Set `TRELLIS_REPLAY_COPIES` to a directory holding copies of retained run directories, each laid out as
`<copy>/evaluations/<run id>/manifest.json`. Without it these tests skip, so CI and routine runs never touch a sample.
The directory is the caller's own disposable copy: the test reads it and never writes to it, and it proves that by
digesting every file before and after. The assertions print and compare only counts and statuses, so a failure message
carries no path content, prompt or image. Never commit, attach or paste a copy or its output beyond those counts.
"""

import hashlib
import json
import os
from pathlib import Path

import pytest

from standalone_support import read
from trellis_studio.engine_adapter import EvaluationFailed, Finished, FinishedOutput, MissingOutput

COPIES = os.environ.get("TRELLIS_REPLAY_COPIES")
pytestmark = pytest.mark.skipif(not COPIES, reason="TRELLIS_REPLAY_COPIES names no disposable copies")


def run_directories() -> list[Path]:
    root = Path(COPIES or "")
    return sorted(manifest.parent.parent.parent for manifest in root.glob("*/evaluations/*/manifest.json"))


def digest_tree(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.mark.parametrize("run_dir", run_directories(), ids=lambda path: path.name)
def test_a_retained_run_reads_with_every_output_attributed_and_the_copy_unchanged(run_dir: Path) -> None:
    evaluation = next((run_dir / "evaluations").iterdir())
    manifest = json.loads((evaluation / "manifest.json").read_text())
    expected = sum(len(replica["outputs"]) for replica in manifest["replicas"])
    before = digest_tree(run_dir)

    report = read(run_dir, expected, run_id=evaluation.name)

    assert isinstance(report, Finished)
    assert len(report.outputs) == expected
    listed = [output for replica in manifest["replicas"] for output in replica["outputs"]]
    for output, produced in zip(report.outputs, listed, strict=True):
        if isinstance(output, FinishedOutput | EvaluationFailed) and output.image_path is not None:
            assert hashlib.sha256(output.image_path.read_bytes()).hexdigest() == produced["sha256"]
        if isinstance(output, MissingOutput):
            assert produced["status"] == "missing" or produced["identity"]["run_id"] != manifest["run_id"]
    assert digest_tree(run_dir) == before
