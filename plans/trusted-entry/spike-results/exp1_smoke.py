"""Smoke: handle-only flow against the fake API. Prints what the outgoing request carries."""

import asyncio
import json
import sys
from pathlib import Path

import lab

SCRATCH = Path(sys.argv[1])


async def main() -> None:
    vault = lab.Vault(SCRATCH / "vault" / "vault.json")
    vault.set(lab.HANDLE, lab.CANARY)
    sc = lab.Scenario(tool_calls=[("mcp__trellis__use_trusted", {"handle": lab.HANDLE})], final="done using handle")
    r = await lab.run("smoke", SCRATCH / "runs" / "smoke", vault, sc, "Please use the trusted handle demo_token.")
    print(r.jsonable())
    for q in r.api_requests:
        b = q["body"]
        print(q["path"], "tools:", [t.get("name") for t in b.get("tools", [])] if isinstance(b, dict) else None)
    print("hits:", json.dumps(lab.report(r, vault.encodings()), indent=1))
    print("messages:", [type(m).__name__ for m in r.messages])
    print("exc:", r.exception)


asyncio.run(main())
