"""Raw runner-error surfaces, using stub CLIs that emit the canary the way a failing runner might.

(a) stub prints a malformed stdout line containing the canary
(b) stub writes the canary to stderr and exits 1
(c) real bundled CLI with --debug to stderr on the NEGATIVE (value-returning) tool control
usage: python exp3_runner_errors.py SCRATCH_DIR RESULTS_JSON
"""

import asyncio
import json
import logging
import stat
import sys
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

import lab

SCRATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])


async def stub_run(name: str, script_body: str, vault: lab.Vault):
    d = SCRATCH / "runs" / name
    d.mkdir(parents=True, exist_ok=True)
    stub = d / "stub_cli.sh"
    stub.write_text("#!/bin/sh\n" + script_body)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    stderr_lines: list[str] = []
    handler = lab.ListHandler()
    lg = logging.getLogger("claude_agent_sdk")
    lg.addHandler(handler)
    lg.setLevel(logging.DEBUG)
    exc = None
    msgs = []
    try:
        opts = ClaudeAgentOptions(cli_path=str(stub), stderr=stderr_lines.append, cwd=str(d), tools=[], setting_sources=[])
        async with ClaudeSDKClient(options=opts) as c:
            await c.query("hi")
            async for m in c.receive_response():
                msgs.append(m)
    except BaseException as e:  # noqa: BLE001
        exc = e
    finally:
        lg.removeHandler(handler)
    needles = vault.encodings()
    return {
        "exception_type": type(exc).__name__ if exc else None,
        "exception_text_has_canary": bool(exc and any(n in str(exc) for n in needles)),
        "exception_text_excerpt": str(exc)[:220] if exc else None,
        "stderr_callback_has_canary": any(n in "\n".join(stderr_lines) for n in needles),
        "sdk_logger_has_canary": any(n in "\n".join(handler.lines) for n in needles),
        "sdk_logger_levels_with_canary": sorted({l.split(" ")[1] for l in handler.lines if any(n in l for n in needles)}),
    }


async def main() -> None:
    vault = lab.Vault(SCRATCH / "vault" / "vault.json")
    vault.set(lab.HANDLE, lab.CANARY)
    out: dict = {}
    out["a_malformed_stdout_line"] = await stub_run(
        "e3a", f'while read l; do echo \'{{"type":"system","subtype":"init" {lab.CANARY}\'; sleep 1; done\n', vault)
    out["b_stderr_and_exit1"] = await stub_run(
        "e3b", f'echo "fatal: bad credential {lab.CANARY}" 1>&2\nexit 1\n', vault)
    # (c) --debug to stderr with the negative-control tool
    sc = lab.Scenario([("mcp__trellis__use_trusted", {"handle": lab.HANDLE})], "done")
    r = await lab.run("e3c", SCRATCH / "runs" / "e3c", vault, sc, "Use the trusted handle demo_token.", leak_tools=True,
                      extra_args={"debug": None})
    needles = vault.encodings()
    out["c_debug_to_stderr_negative_control"] = {
        "stderr_lines": len(r.stderr_lines),
        "stderr_has_canary": any(n in "\n".join(r.stderr_lines) for n in needles),
        "stderr_sample": r.stderr_lines[:3],
    }
    r2 = await lab.run("e3d", SCRATCH / "runs" / "e3d", vault, sc, "Use the trusted handle demo_token.", leak_tools=False,
                       extra_args={"debug": None})
    out["d_debug_to_stderr_handle_flow"] = {"stderr_lines": len(r2.stderr_lines), "stderr_has_canary": any(n in "\n".join(r2.stderr_lines) for n in needles)}
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


asyncio.run(main())
