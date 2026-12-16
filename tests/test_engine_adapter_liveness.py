"""The engine adapter reads liveness of the process it launched (slice #109, R3, R4, R5, A11, A12; live baseline
slice 1), against the real substitute engine process.

What these tests fix beyond `tests/test_engine_adapter_contract.py`, all of it in the adapter module:

- `launch` returns the identity of the process it started with the operating system's start time of that process, and
  `read(run, expected_outputs)` reports `NotYetReported` or `Running(0, 1)` while that process lives and has said
  nothing or `running`.
- It returns `Interrupted(None)` only when the process identified by `run.process` (its id and its start time as the
  operating system reports it) is gone and the files hold neither a manifest nor a terminal status. A process that has
  ended counts as gone whether or not it has been reaped.
- A status or manifest in a shape the adapter does not know raises `MalformedReport` while the process is alive and is
  `Interrupted(Explanation.RESULT_UNRECOGNIZED)` once it is gone, with nothing of the file kept or logged.

Everything about the report is read after the process is observed gone, so a run that finishes and exits between the
two is never reported interrupted. That ordering is not tested here, because a test cannot choose the instant.
"""

import asyncio
import json
import logging
import os
import signal
from pathlib import Path

import pytest

from baseline_support import PNG, WORKFLOW_BYTES, SubstituteEngine, live_identity
from trellis_studio.engine_adapter import (
    Check,
    EngineAdapter,
    EngineCommands,
    EngineReport,
    Interrupted,
    LaunchedRun,
    LaunchRequest,
    MalformedReport,
    NotYetReported,
    Running,
    SlotBinding,
)
from trellis_studio.explanations import Explanation

ENGINE_TEXT = "ENGINE-FREE-TEXT-9c2d"


def request(tmp_path: Path) -> LaunchRequest:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ref.png").write_bytes(PNG)
    return LaunchRequest(
        run_id="run-1",
        target_dir=tmp_path / "attempt" / "target",
        run_dir=tmp_path / "attempt" / "run",
        workflow=WORKFLOW_BYTES,
        seed=11,
        bindings=(SlotBinding("style_ref", tmp_path / "ref.png", "structure"),),
        checks=(Check("aesthetic-floor", "aesthetic"),),
    )


def status_file(run: LaunchedRun) -> Path:
    return run.run_dir / "evaluations" / run.run_id / "status.json"


async def reported(adapter: EngineAdapter, run: LaunchedRun, until: type) -> EngineReport:
    """Read until the report has the given variant, failing with a clear message at the deadline."""
    found: list[EngineReport] = []

    async def poll() -> bool:
        found[:] = [await adapter.read(run, 1)]
        return isinstance(found[0], until)

    loop = asyncio.get_running_loop()
    deadline = loop.time() + 30
    while not await poll():
        if loop.time() > deadline:
            raise AssertionError(f"timed out waiting for a {until.__name__} report, last {found[0]!r}")
        await asyncio.sleep(0.02)
    return found[0]


async def kill_and_reap(run: LaunchedRun) -> None:
    os.kill(run.process.pid, signal.SIGKILL)
    await asyncio.to_thread(os.waitpid, run.process.pid, 0)  # our child: reaping leaves it wholly gone


def test_a_live_process_reporting_running_is_zero_of_one_and_a_killed_one_is_interrupted(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    adapter = EngineAdapter(engine.commands, "http://127.0.0.1:8188")

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path))
        await reported(adapter, run, Running)
        assert await adapter.read(run, 1) == Running(completed=0, total=1)
        await kill_and_reap(run)
        assert await reported(adapter, run, Interrupted) == Interrupted(explanation=None)

    asyncio.run(scenario())


def test_a_live_process_that_has_written_nothing_is_not_yet_reported(tmp_path: Path) -> None:
    adapter = EngineAdapter(EngineCommands(("unused",), ("unused",)), "http://127.0.0.1:8188")
    run = LaunchedRun("run-1", tmp_path / "run", live_identity())

    assert asyncio.run(adapter.read(run, 1)) == NotYetReported()


def test_an_unrecognized_status_is_a_typed_failure_while_the_engine_is_alive_and_interrupted_without_its_text_when_gone(
    engine: SubstituteEngine, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    adapter = EngineAdapter(engine.commands, "http://127.0.0.1:8188")

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path))
        await reported(adapter, run, Running)
        status = json.loads(status_file(run).read_text())
        status["state"] = f"not-a-state {ENGINE_TEXT}"
        status_file(run).write_text(json.dumps(status))
        try:
            with pytest.raises(MalformedReport):
                await adapter.read(run, 1)
        finally:
            await kill_and_reap(run)
        with caplog.at_level(logging.DEBUG):
            report = await adapter.read(run, 1)
        assert report == Interrupted(explanation=Explanation.RESULT_UNRECOGNIZED)
        assert ENGINE_TEXT not in repr(report) + caplog.text

    asyncio.run(scenario())


def test_a_killed_engine_whose_manifest_is_unreadable_is_interrupted_as_unrecognized(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    adapter = EngineAdapter(engine.commands, "http://127.0.0.1:8188")

    async def scenario() -> None:
        run = await adapter.launch(request(tmp_path))
        await reported(adapter, run, Running)
        await kill_and_reap(run)
        (status_file(run).parent / "manifest.json").write_text(f'{{"state": {ENGINE_TEXT}')
        assert await adapter.read(run, 1) == Interrupted(explanation=Explanation.RESULT_UNRECOGNIZED)

    asyncio.run(scenario())
