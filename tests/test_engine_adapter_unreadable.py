"""The engine adapter reads an unreadable report from an engine that is gone (slice #138, R1-R4, A12), against the real
substitute engine process where a process is needed.

The interface these tests fix, all of it in the adapter module and nothing new in its signatures: `read(run)` returns
`Interrupted(outputs=())` when the process identified by `run.process` is gone (it does not exist, it is a zombie, or
its id is held by a process with another start time) and the engine's status or manifest is malformed or unreadable.
That holds whatever else the files say: outputs the status records as finished are not kept when the report is
unreadable, because a malformed report cannot be told from a partly written one. While the process is alive the same
files still raise `MalformedReport` (tests/test_engine_adapter.py, tests/test_engine_adapter_liveness.py), and a
manifest that reads decides the report whatever the process is doing.

R3: the adapter's log line for this case names the run id and a fixed reason, never what the file held.
"""

import asyncio
import json
import os
import signal
from pathlib import Path

from baseline_support import SubstituteEngine, wait_until
from test_engine_adapter import request
from test_engine_adapter_liveness import recorded, reported
from trellis_studio.engine_adapter import EngineAdapter, Interrupted

ENGINE_TEXT = "ENGINE-FREE-TEXT-9c2d"


def test_a_killed_engine_whose_manifest_is_unreadable_keeps_none_of_the_outputs_its_status_recorded(
    engine: SubstituteEngine, tmp_path: Path
) -> None:
    engine.report(crash_after=1)
    adapter = EngineAdapter(engine.command)
    run_dir = tmp_path / "run"

    async def scenario() -> None:
        run = await adapter.launch(request(run_dir))
        engine.release_render()
        wait_until(lambda: recorded(run_dir / "status.json") == 1, "one output recorded")
        assert json.loads((run_dir / "status.json").read_text())["outputs"][0]["status"] == "scored"
        os.kill(run.process.pid, signal.SIGKILL)
        await asyncio.to_thread(os.waitpid, run.process.pid, 0)  # our child: reaping leaves it wholly gone
        (run_dir / "manifest.json").write_text(f'{{"evaluation_version": {ENGINE_TEXT}')
        assert await reported(adapter, run, Interrupted) == Interrupted(outputs=())

    asyncio.run(scenario())
