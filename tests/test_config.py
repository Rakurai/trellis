"""`load_config` reads the Trellis config file named by the XDG convention."""

from __future__ import annotations

from pathlib import Path

import pytest

from trellis.config import load_config
from trellis.errors import ConfigError
from trellis.models import CheckReport, CheckResult

VALID = """
[comfyui]
url = "http://127.0.0.1:8188"

[local]
base_url = "http://127.0.0.1:8080/v1"
model = "local-alias"
key_env = "LOCAL_KEY"

[frontier]
base_url = "https://frontier.example/v1"
model = "frontier-alias"
key_env = "FRONTIER_KEY"
"""


def _write(root: Path, text: str) -> None:
    target = root / "trellis" / "config.toml"
    target.parent.mkdir(parents=True)
    target.write_text(text)


def test_valid_file_is_loaded(tmp_path: Path) -> None:
    _write(tmp_path, VALID)
    config = load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert config.comfyui_url == "http://127.0.0.1:8188"
    assert config.local.base_url == "http://127.0.0.1:8080/v1"
    assert config.local.model == "local-alias"
    assert config.local.key_env == "LOCAL_KEY"
    assert config.frontier.key_env == "FRONTIER_KEY"


@pytest.mark.parametrize("xdg", [None, ""])
def test_home_default_when_xdg_unset_or_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, xdg: str | None
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    _write(tmp_path / ".config", VALID)
    environ = {} if xdg is None else {"XDG_CONFIG_HOME": xdg}
    assert load_config(environ).local.model == "local-alias"


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as caught:
        load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert caught.value.reason == "config-missing"
    assert str(tmp_path / "trellis" / "config.toml") in str(caught.value)


def test_not_toml_names_file_not_content(tmp_path: Path) -> None:
    _write(tmp_path, "secret-looking = = garbage")
    with pytest.raises(ConfigError) as caught:
        load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert caught.value.reason == "config-malformed"
    assert "config.toml" in str(caught.value)
    assert "garbage" not in str(caught.value)


def test_missing_table(tmp_path: Path) -> None:
    _write(tmp_path, VALID.replace("[frontier]", "[other]"))
    with pytest.raises(ConfigError) as caught:
        load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert caught.value.reason == "config-malformed"
    assert "frontier" in str(caught.value)


def test_missing_field(tmp_path: Path) -> None:
    _write(tmp_path, VALID.replace('model = "local-alias"\n', ""))
    with pytest.raises(ConfigError) as caught:
        load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert caught.value.reason == "config-malformed"
    assert "local.model" in str(caught.value)


def test_wrong_type_does_not_echo_value(tmp_path: Path) -> None:
    _write(tmp_path, VALID.replace('key_env = "LOCAL_KEY"', "key_env = 12345"))
    with pytest.raises(ConfigError) as caught:
        load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert caught.value.reason == "config-malformed"
    assert "local.key_env" in str(caught.value)
    assert "12345" not in str(caught.value)


def test_empty_string_is_malformed(tmp_path: Path) -> None:
    _write(tmp_path, VALID.replace('url = "http://127.0.0.1:8188"', 'url = ""'))
    with pytest.raises(ConfigError) as caught:
        load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert caught.value.reason == "config-malformed"
    assert "comfyui.url" in str(caught.value)


def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    _write(tmp_path, VALID + '\n[extra]\nx = 1\n[local.more]\ny = 2\n')
    config = load_config({"XDG_CONFIG_HOME": str(tmp_path)})
    assert config.frontier.model == "frontier-alias"


def test_check_result_status_and_reason_must_agree() -> None:
    with pytest.raises(ValueError):
        CheckResult(resource="local", status="ok", reason="timeout")
    with pytest.raises(ValueError):
        CheckResult(resource="local", status="failed")


def test_check_result_serializes_all_five_fields_and_report_ok() -> None:
    ok = CheckResult(resource="comfyui", status="ok")
    assert set(ok.model_dump()) == {
        "resource",
        "status",
        "reason",
        "http_status_class",
        "variable",
    }
    failed = CheckResult(resource="local", status="failed", reason="timeout")
    assert CheckReport(results=(ok,)).ok
    assert not CheckReport(results=(ok, failed)).ok
