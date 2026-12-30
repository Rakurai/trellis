"""What the studio takes from the environment. No credential is stored: the commands inherit the variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

REQUIRED = ("ANTHROPIC_API_KEY",)


@dataclass(frozen=True)
class Settings:
    clo: str = "clo"
    agent_model: str | None = None
    comfyui: Path | None = None
    """The ComfyUI installation each project's own instance runs from."""
    missing: tuple[str, ...] = ()
    """The credentials missing for Studio replies."""


def read_settings(environment: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if environment is None else environment
    return Settings(
        clo=env.get("TRELLIS_CLO", "clo"),
        agent_model=env.get("TRELLIS_AGENT_MODEL"),
        comfyui=Path(env["TRELLIS_COMFYUI_DIR"]).expanduser().resolve() if env.get("TRELLIS_COMFYUI_DIR") else None,
        missing=tuple(name for name in REQUIRED if not env.get(name)),
    )
