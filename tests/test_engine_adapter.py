"""The engine adapter against the real substitute engine process (slice #65, R1, R4, R5, R7, R8)."""

import asyncio
import json
import logging
import os
import signal
import sys
from pathlib import Path

import pytest

from baseline_support import SubstituteEngine, live_identity, wait_until
from substitute_engine import SCORES, fake_png
from trellis_studio.engine_adapter import (
    Check,
    EngineAdapter,
    EngineReport,
    EngineUnavailable,
    Finished,
    FinishedOutput,
    LaunchedRun,
    LaunchRequest,
    MalformedReport,
    NotYetReported,
    ProcessIdentity,
    Running,
    SlotBinding,
)


def _identity() -> ProcessIdentity:
    """A process that is running (this test process): these tests read what the files say, not whether it died."""
    return live_identity()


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


async def settled(adapter: EngineAdapter, run: LaunchedRun) -> EngineReport:
    while True:
        report = await adapter.read(run)
        if isinstance(report, Finished):
            return report
        await asyncio.sleep(0.02)


def test_launch_hands_the_engine_a_byte_exact_workflow_and_the_goal_and_reports_progress_then_images(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    adapter = EngineAdapter(engine.command)
    assert adapter.capacity == 1

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        assert run.process.pid > 0
        (invocation,) = await asyncio.to_thread(engine.await_launches, 1)
        assert invocation.workflow == WORKFLOW
        assert invocation.seeds == [11, 12]
        assert invocation.bindings == [{"slot": "style", "reference_file": str(tmp_path / "run" / "ref.png")}]
        assert invocation.evaluation_version == "eval-3"

        await asyncio.to_thread(
            wait_until, lambda: (tmp_path / "run" / "status.json").exists(), "the engine's first status"
        )
        assert await adapter.read(run) == Running(completed=0, total=1)

        engine.release_render()
        report = await settled(adapter, run)
        assert isinstance(report, Finished)
        assert report.evaluation_version == "eval-3"
        (output,) = report.outputs
        assert isinstance(output, FinishedOutput)
        assert (output.replica_index, output.scores) == (0, SCORES)
        assert output.image_path.read_bytes() == fake_png(11)

    asyncio.run(scenario())


def test_a_lingering_engine_process_after_the_terminal_status_still_reads_as_finished(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.linger_after_finishing()
    adapter = EngineAdapter(engine.command)

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        engine.release_render()
        assert isinstance(await settled(adapter, run), Finished)
        os.kill(run.process.pid, 0)  # still alive
        assert isinstance(await adapter.read(run), Finished)
        engine.release_exit()

    asyncio.run(scenario())


def test_a_running_status_never_overrides_a_manifest_backed_finish(tmp_path: Path) -> None:
    (tmp_path / "outputs").mkdir()
    (tmp_path / "outputs" / "00000.png").write_bytes(b"png")
    (tmp_path / "status.json").write_text(json.dumps({"state": "running", "completed": 0, "total": 1}))
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "evaluation_version": "eval-3",
                "outputs": [
                    {"replica_index": 0, "file": "outputs/00000.png", "status": "scored", "scores": {"a": 1.0}}
                ],
            }
        )
    )
    run = LaunchedRun("run-1", tmp_path, _identity())
    assert isinstance(asyncio.run(EngineAdapter(["x"]).read(run)), Finished)


def test_nothing_written_yet_is_not_yet_reported_while_the_engine_is_alive(tmp_path: Path) -> None:
    adapter = EngineAdapter([sys.executable, "-c", "import time; time.sleep(60)"])

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        try:
            assert await adapter.read(run) == NotYetReported()
        finally:
            os.kill(run.process.pid, signal.SIGKILL)

    asyncio.run(scenario())


def test_a_nonexistent_engine_command_is_a_typed_failure_with_no_runner_detail(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    adapter = EngineAdapter([str(tmp_path / "no-such-engine-SECRET")])
    with caplog.at_level(logging.DEBUG, logger="trellis_studio"), pytest.raises(EngineUnavailable) as raised:
        asyncio.run(adapter.launch(request(tmp_path / "run")))
    assert "SECRET" not in str(raised.value)
    assert "SECRET" not in caplog.text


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
