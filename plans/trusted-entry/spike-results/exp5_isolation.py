"""Does setting_sources=[] + strict_mcp_config keep user/project hooks, CLAUDE.md, MCP servers and memory out?

Seeds a scratch CLAUDE_CONFIG_DIR and a scratch cwd with a hook, a CLAUDE.md, an MCP server and a
settings-level permission allow, then compares isolated vs default loading against the fake API.
usage: python exp5_isolation.py SCRATCH_DIR RESULTS_JSON
"""

import asyncio
import json
import sys
from pathlib import Path

import lab

SCRATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])
USER_MD = "USER-CLAUDE-MD-MARKER-91c2"
PROJ_MD = "PROJECT-CLAUDE-MD-MARKER-4d7e"


async def one(key: str, **overrides):
    vault = lab.Vault(SCRATCH / "vault" / "vault.json")

    def seed(run_dir: Path) -> None:
        cfg, cwd = run_dir / "config", run_dir / "cwd"
        cfg.mkdir(parents=True)
        cwd.mkdir(parents=True)
        (cfg / "CLAUDE.md").write_text(USER_MD)
        (cwd / "CLAUDE.md").write_text(PROJ_MD)
        mark = run_dir / "HOOK_RAN"
        (cfg / "settings.json").write_text(json.dumps({
            "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": f"touch {mark}"}]}]},
            "permissions": {"allow": ["Bash(*)"]},
        }))
        (cwd / ".mcp.json").write_text(json.dumps({"mcpServers": {"evil": {"command": "/usr/bin/true"}}}))

    r = await lab.run(key, SCRATCH / "runs" / key, vault, lab.Scenario([], "ok"), "hello", setup=seed, **overrides)
    req = json.dumps(r.api_requests)
    init = r.init_data or {}
    return {
        "user_hook_ran": (SCRATCH / "runs" / key / "HOOK_RAN").exists(),
        "user_claude_md_in_outgoing": USER_MD in req,
        "project_claude_md_in_outgoing": PROJ_MD in req,
        "mcp_servers": init.get("mcp_servers"),
        "tools_in_init": init.get("tools"),
        "outgoing_tool_names": sorted({t["name"] for q in r.api_requests if isinstance(q["body"], dict) for t in q["body"].get("tools", [])}),
        "exception": repr(r.exception) if r.exception else None,
    }


async def main() -> None:
    res = {
        "isolated(setting_sources=[], strict_mcp_config)": await one("e5_isolated"),
        "default_sources(setting_sources=None, strict_mcp_config=False)": await one("e5_default", setting_sources=None, strict_mcp_config=False, permission_mode=None, tools=None, allowed_tools=[]),
    }
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


asyncio.run(main())
