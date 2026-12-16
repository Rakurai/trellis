"""The engine adapter against the real substitute engine process (slice #65, R1, R4, R5, R7, R8)."""

import asyncio
import sys
from pathlib import Path

import pytest

from baseline_support import live_identity
from trellis_studio.engine_adapter import (
    Check,
    EngineAdapter,
    LaunchedRun,
    LaunchRequest,
    MalformedReport,
    SlotBinding,
)

WORKFLOW = b'{"9": {"class_type": "SaveImage"}}\n'


def request(run_dir: Path) -> LaunchRequest:
    return LaunchRequest(
        run_id="run-1",
        run_dir=run_dir,
        workflow=WORKFLOW,
        evaluation_version="eval-3",
        seeds=(11, 12),
        output_count=1,
        bindings=(SlotBinding("style", run_dir / "ref.png"),),
        checks=(Check("aesthetic-floor", "aesthetic"),),
    )


MALFORMED_REPORTS = [
    ("not json", None),
    ('{"state": "running", "completed": "0", "total": 1}', None),
    ('{"state": "running", "completed": 2, "total": 1}', None),
    ('{"state": "succeeded", "completed": 1, "total": 1}', None),
    (None, '{"evaluation_version": "e", "outputs": [{"replica_index": 0}]}'),
    (
        None,
        '{"evaluation_version": "e", "outputs": '
        '[{"replica_index": 0, "file": "../x.png", "status": "scored", "scores": {}}]}',
    ),
    (
        None,
        '{"evaluation_version": "e", "outputs": '
        '[{"replica_index": 0, "file": "missing.png", "status": "scored", "scores": {}}]}',
    ),
]


def write_report(tmp_path: Path, status: str | None, manifest: str | None) -> Path:
    """A run directory holding exactly the given status and manifest text, and an image outside it."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (tmp_path / "x.png").write_bytes(b"outside")
    if status is not None:
        (run_dir / "status.json").write_text(status)
    if manifest is not None:
        (run_dir / "manifest.json").write_text(manifest)
    return run_dir


@pytest.mark.parametrize(("status", "manifest"), MALFORMED_REPORTS)
def test_a_malformed_status_or_manifest_is_a_typed_failure_while_the_engine_process_is_alive(
    tmp_path: Path, status: str | None, manifest: str | None
) -> None:
    run_dir = write_report(tmp_path, status, manifest)
    with pytest.raises(MalformedReport):
        asyncio.run(EngineAdapter([sys.executable]).read(LaunchedRun("run-1", run_dir, live_identity())))
