"""Shared helpers for the session-recovery spike."""
import os, json
from pathlib import Path
from claude_agent_sdk import ClaudeAgentOptions

SPIKE = Path(__file__).resolve().parent
PROJ = SPIKE / "proj"
# Project-local Claude config dir, inside the Git directory (never versioned).
CONFIG = PROJ / ".git" / "trellis-studio" / "claude"

def opts(**kw):
    env = dict(kw.pop("env", {}))
    env.setdefault("CLAUDE_CONFIG_DIR", str(CONFIG))
    base = dict(
        cwd=str(PROJ),
        tools=[],                # no built-in tools
        setting_sources=[],      # SDK isolation: no user/project settings
        env=env,
        system_prompt="You are a terse test assistant.",
        max_turns=3,
    )
    base.update(kw)
    return ClaudeAgentOptions(**base)
