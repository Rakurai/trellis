"""Can the agent's reach be limited to a named tool set, with the draft operation the only write?

Fake API model issues: an MCP tool outside allowed_tools, then built-in Bash. Checks the denial text
and that a PreToolUse hook sees (and can deny) every attempt, the way an operation boundary would.
usage: python exp7_permissions.py SCRATCH_DIR RESULTS_JSON
"""

import asyncio
import json
import sys
from pathlib import Path

from claude_agent_sdk import HookMatcher

import lab

SCRATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])


async def main() -> None:
    vault = lab.Vault(SCRATCH / "vault" / "vault.json")
    seen: list[str] = []

    async def pre(inp, tool_use_id, ctx):
        seen.append(inp["tool_name"])  # names only; never log tool_input
        if inp["tool_name"] not in {"mcp__trellis__list_trusted_handles", "mcp__trellis__use_trusted"}:
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "Not an allowed operation."}}
        return {}

    sc = lab.Scenario([("mcp__trellis__failing_tool", {"handle": lab.HANDLE}), ("mcp__trellis__use_trusted", {"handle": lab.HANDLE})], "done")
    # A: dontAsk, failing_tool deliberately NOT in allowed_tools
    ra = await lab.run("e7a", SCRATCH / "runs" / "e7a", vault, sc, "go", allowed_tools=["mcp__trellis__use_trusted", "mcp__trellis__list_trusted_handles"])
    tail_a = [q["body"]["messages"][-1] for q in ra.api_requests if isinstance(q["body"], dict)][1:]
    # B: same plus PreToolUse hook
    seen.clear()
    rb = await lab.run("e7b", SCRATCH / "runs" / "e7b", vault, sc, "go", allowed_tools=["mcp__trellis__use_trusted", "mcp__trellis__list_trusted_handles", "mcp__trellis__failing_tool"],
                       hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[pre])]})
    tail_b = [q["body"]["messages"][-1] for q in rb.api_requests if isinstance(q["body"], dict)][1:]
    out = {
        "A_dontAsk_tool_not_in_allowed": json.dumps(tail_a)[:700],
        "B_pretooluse_hook_denied_tool_results": json.dumps(tail_b)[:700],
        "B_hook_saw_tool_names": list(seen),
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


asyncio.run(main())
