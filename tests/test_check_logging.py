"""`check_resources` never lets a key into its result, its logs or an exception."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from tests.fake_http import serve
from tests.test_check import write_config
from trellis import operations

BAD_KEY = "bad\nkey-secret-5e1a"
GOOD_KEY = "good-key-secret-9c07"


def test_unusable_key_is_a_failed_result_and_no_log_or_output_carries_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with serve() as comfyui, serve() as local, serve() as frontier:
        write_config(tmp_path, comfyui.url, local.url, frontier.url)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.setenv("TEST_LOCAL_KEY", BAD_KEY)
        monkeypatch.setenv("TEST_FRONTIER_KEY", GOOD_KEY)

        report = operations.check_resources(timeout=5)

    by_resource = {entry.resource: entry for entry in report.results}
    assert (by_resource["local"].reason, by_resource["local"].variable) == (
        "invalid-request",
        "TEST_LOCAL_KEY",
    )
    assert by_resource["frontier"].status == "ok"
    assert local.seen == []
    assert caplog.records, "the operation must log its start and outcome"
    text = caplog.text + report.model_dump_json()
    assert "secret" not in text
