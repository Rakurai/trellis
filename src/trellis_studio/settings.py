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
    workflow_dir: Path | None = None
    project_root: Path | None = None


def read_settings(environment: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if environment is None else environment

    def directory(key: str) -> Path | None:
        return Path(env[key]).expanduser().resolve() if env.get(key) else None

    return Settings(
        clo=env.get("TRELLIS_CLO", "clo"),
        agent_model=env.get("TRELLIS_AGENT_MODEL"),
        comfyui=directory("TRELLIS_COMFYUI_DIR"),
        workflow_dir=directory("TRELLIS_WORKFLOW_DIR"),
        project_root=directory("TRELLIS_PROJECT_ROOT"),
        missing=tuple(name for name in REQUIRED if not env.get(name)),
    )
