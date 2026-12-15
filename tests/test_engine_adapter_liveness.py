"""The engine adapter reads liveness of the process it launched (slice #109, R3, R4, R5, A10-A12), against the real
substitute engine process.

The interface these tests fix, all of it in the adapter module:

- `Interrupted(outputs)`, a new `EngineReport` variant, frozen. `outputs` is a tuple of the same `Output` variants a
  `Finished` report holds, built from the outputs the status file records as finished (A10, PROVISIONAL), in the order
  recorded, and empty when it records none or none exists.
- `read(run)` returns it only when the process identified by `run.process` (its id and its start time as the operating
  system reports it) is gone and the files hold neither a manifest nor a terminal status. A process that has ended
  counts as gone whether or not it has been reaped. A process id held by a process with another start time is not the
  engine. While that process is alive a malformed status or manifest raises `MalformedReport`, including a malformed
  `outputs` list in the status file. When it is gone, a malformed status or manifest is `Interrupted(outputs=())`
  (tests/test_engine_adapter_unreadable.py).
- `launch` returns the identity of the process it started with the operating system's start time of that process.

Everything about the report is read after the process is observed gone, so a run that finishes and exits between the
two is never reported interrupted. That ordering is not tested here, because a test cannot choose the instant.
"""

import asyncio
import dataclasses
import json
import os
import signal
import sys
from pathlib import Path

import pytest

from baseline_support import SubstituteEngine, wait_until
from substitute_engine import SCORES, fake_png
from test_engine_adapter import request
from trellis_studio.engine_adapter import (
    EngineAdapter,
    EngineReport,
    FinishedOutput,
    LaunchedRun,
    MalformedReport,
    NotYetReported,
    Running,
)


def recorded(status: Path) -> object:
    """The number of finished outputs the status file records, or None until the engine has written it."""
    try:
        return json.loads(status.read_text()).get("completed")
    except (FileNotFoundError, ValueError):
        return None


async def reported(adapter: EngineAdapter, run: LaunchedRun, until: type) -> EngineReport:
    """Read until the report has the given variant, failing with a clear message at the deadline."""
    found: list[EngineReport] = []

    async def poll() -> bool:
        found[:] = [await adapter.read(run)]
        return isinstance(found[0], until)

    loop = asyncio.get_running_loop()
    deadline = loop.time() + 30
    while not await poll():
        if loop.time() > deadline:
            raise AssertionError(f"timed out waiting for a {until.__name__} report, last {found[0]!r}")
        await asyncio.sleep(0.02)
    return found[0]


def test_an_engine_that_is_alive_is_never_interrupted_before_or_after_it_first_reports(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    adapter = EngineAdapter(engine.command)

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        try:
            wait_until(lambda: (tmp_path / "run" / "status.json").exists(), "the engine's first status")
            assert await adapter.read(run) == Running(completed=0, total=1)
        finally:
            os.kill(run.process.pid, signal.SIGKILL)

    asyncio.run(scenario())


def test_a_process_that_is_gone_with_nothing_reported_is_interrupted_with_no_outputs(tmp_path: Path) -> None:
    from trellis_studio.engine_adapter import Interrupted

    adapter = EngineAdapter([sys.executable, "-c", "import time; time.sleep(60)"])

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        assert await adapter.read(run) == NotYetReported()
        os.kill(run.process.pid, signal.SIGKILL)
        assert await reported(adapter, run, Interrupted) == Interrupted(outputs=())

    asyncio.run(scenario())


def test_an_interrupted_run_reports_the_outputs_its_status_records_as_finished(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    from trellis_studio.engine_adapter import Interrupted

    engine.report(crash_after=2)
    adapter = EngineAdapter(engine.command)
    batch = dataclasses.replace(request(tmp_path / "run"), seeds=(11, 12, 13), output_count=3)

    async def scenario() -> None:
        run = await adapter.launch(batch)
        engine.release_render()
        wait_until(lambda: recorded(tmp_path / "run" / "status.json") == 2, "two outputs recorded")
        assert await adapter.read(run) == Running(completed=2, total=3)
        engine.release_exit()
        report = await reported(adapter, run, Interrupted)
        assert isinstance(report, Interrupted)
        assert [(o.replica_index, o.scores) for o in report.outputs if isinstance(o, FinishedOutput)] == [
            (0, SCORES),
            (1, SCORES),
        ]
        assert len(report.outputs) == 2
        images = [o.image_path.read_bytes() for o in report.outputs if isinstance(o, FinishedOutput)]
        assert images == [fake_png(11), fake_png(12)]
        assert not (tmp_path / "run" / "manifest.json").exists()

    asyncio.run(scenario())


def test_a_malformed_record_of_finished_outputs_is_a_typed_failure_while_the_engine_is_alive(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.report(crash_after=1)
    adapter = EngineAdapter(engine.command)
    status = tmp_path / "run" / "status.json"

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path / "run"))
        engine.release_render()
        wait_until(lambda: recorded(status) == 1, "one output recorded")
        body = json.loads(status.read_text())
        body["outputs"][0]["status"] = "not-a-status"
        status.write_text(json.dumps(body))
        try:
            with pytest.raises(MalformedReport):
                await adapter.read(run)
        finally:
            os.kill(run.process.pid, signal.SIGKILL)

    asyncio.run(scenario())
