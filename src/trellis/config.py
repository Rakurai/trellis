"""Trellis's own configuration file: where the resources are and which variable holds each key."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from trellis.errors import ConfigError


class TierConfig(BaseModel):
    """One model endpoint: its base URL, model alias, and the name of the variable holding its key."""

    model_config = ConfigDict(frozen=True)

    base_url: str
    model: str
    key_env: str


class TrellisConfig(BaseModel):
    """The checked resources' configuration."""

    model_config = ConfigDict(frozen=True)

    comfyui_url: str
    local: TierConfig
    frontier: TierConfig


def config_path(environ: Mapping[str, str]) -> Path:
    """`$XDG_CONFIG_HOME/trellis/config.toml`, or `~/.config/trellis/config.toml` when unset or empty."""
    xdg = environ.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "trellis" / "config.toml"


def load_config(environ: Mapping[str, str]) -> TrellisConfig:
    """Read and validate the config file. Raises `ConfigError`; messages never contain values."""
    path = config_path(environ)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise ConfigError("config-missing", f"config file not found: {path}") from None
    except OSError as exc:
        raise ConfigError("config-malformed", f"config file unreadable: {path} ({exc.strerror})") from None
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise ConfigError("config-malformed", f"config file is not valid TOML: {path}") from None
    return TrellisConfig(
        comfyui_url=_field(data, path, "comfyui", "url"),
        local=_tier(data, path, "local"),
        frontier=_tier(data, path, "frontier"),
    )


def _tier(data: Mapping[str, Any], path: Path, table: str) -> TierConfig:
    return TierConfig(
        base_url=_field(data, path, table, "base_url"),
        model=_field(data, path, table, "model"),
        key_env=_field(data, path, table, "key_env"),
    )


def _field(data: Mapping[str, Any], path: Path, table: str, name: str) -> str:
    section = data.get(table)
    if not isinstance(section, dict):
        raise ConfigError("config-malformed", f"{path}: missing table [{table}]")
    value = section.get(name)
    if value is None:
        raise ConfigError("config-malformed", f"{path}: missing field {table}.{name}")
    if not isinstance(value, str) or not value:
        raise ConfigError(
            "config-malformed", f"{path}: field {table}.{name} must be a non-empty string"
        )
    return value
