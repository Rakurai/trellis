"""A launch request and a report poller for tests that drive the engine adapter against the substitute engine."""

import asyncio
from pathlib import Path

from baseline_support import PNG, WORKFLOW_BYTES
from trellis_studio.engine_adapter import (
    Check,
    EngineAdapter,
    EngineReport,
    LaunchedRun,
    LaunchRequest,
    SlotBinding,
)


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
