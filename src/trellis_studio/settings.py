"""What the studio takes from the environment. No credential is stored: the commands inherit the variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass

REQUIRED = ("ANTHROPIC_API_KEY",)


@dataclass(frozen=True)
class Settings:
    clo: str = "clo"
    comfy_opt: str = "comfy-opt"
    comfyui_url: str | None = None
    agent_model: str | None = None
    builder_model: str | None = None
    analyst_model: str | None = None
    analyst_base_url: str | None = None
    missing: tuple[str, ...] = ()
    """The required variables that are unset: the Studio Agent and the builder cannot run without them."""


def read_settings(environment: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if environment is None else environment
    return Settings(
        clo=env.get("TRELLIS_CLO", "clo"),
        comfy_opt=env.get("TRELLIS_COMFY_OPT", "comfy-opt"),
        comfyui_url=env.get("COMFYUI_URL"),
        agent_model=env.get("TRELLIS_AGENT_MODEL"),
        builder_model=env.get("TRELLIS_BUILDER_MODEL"),
        analyst_model=env.get("TRELLIS_ANALYST_MODEL"),
        analyst_base_url=env.get("TRELLIS_ANALYST_BASE_URL"),
        missing=tuple(name for name in REQUIRED if not env.get(name)),
    )
