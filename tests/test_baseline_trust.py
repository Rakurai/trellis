"""Trusted values stay out of every attempt surface (slice #134, R4), through real routes and real Git, with the
substitute engine as a separate process, ComfyUI at its HTTP boundary and the Studio Agent a fake. No real render.

A distinctive marker is planted in every untrusted input the studio can carry to a response or a log, one unique
marker per input so a failure names where it came from:

- reference metadata (the stored file name) and reference media bytes;
- the workflow: a node's widget value, its properties and the document's own extra data;
- run config free text: a constraint;
- the engine's free text: the `message` and an extra note on the status file, on the manifest and on each output it
  records, and the evidence string of a detection;
- the ComfyUI response body, for each way it can fail, and a node type name in a good answer;
- the Integration thread: the operator's message, the agent's reply and the raw text of a runtime error.

Surfaces the test reads, for each flow: the body and headers of every response of every route that handles an attempt
(run config, approval, Run again, attempt, output image), every captured log line at DEBUG from every logger, and, for
every marker an attempt record has no reason to hold, every file Trellis wrote for the attempt outside the engine's
run directory. The flows are a finished run, a failed run with Run again, an interrupted run with Run again, a
malformed manifest and status file, an engine that cannot start, ComfyUI failing at approval and at Run again, and an
unreadable thread.

Surfaces it cannot read, and why:
- the real engine's own output: Trellis discards the engine's stdout and stderr, and the real engine redacts nothing
  until comfy-opt ships redaction, so only the substitute's files are exercised (the live demonstration is separate);
- the Studio Agent SDK's session files and transcript: the runtime is a fake here, and the classification of its raw
  errors is pinned by the agent adapter and thread tests;
- the browser console and DOM, which belong to the reviewer's browser tier;
- the thread route and the event stream: the thread route returns the operator's and the agent's own text by design,
  and the event stream carries identifiers and revisions only;
- values the studio shows by design and that are not trusted content: slot names, check ids and labels, binding
  purposes, score axes, the evaluation version and node type names in a completeness message, and the proposal
  version routes, which return the proposal itself.
"""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from baseline_support import (
    PNG,
    REFERENCE,
    SLOT,
    BaselineProject,
    SubstituteEngine,
    allow_outputs,
    complete_run_config,
    open_studio,
    wait_until,
)
from fake_agent import FakeAgent
from position_support import THREAD, converse
from proposal_support import INSTALLED
from run_config_support import workflow_document
from test_baseline_approval import approve, await_complete
from test_baseline_partial import engine_text_anywhere_trellis_wrote
from test_baseline_restart import await_status, record_of
from test_baseline_run_again import error_kind, run_again
from trellis_studio.comfyui import ComfyUIInspector

PREFIX = "TRUSTED-MARKER"
ATTEMPT = "/api/project/attempts"
RUN_CONFIG = "/api/project/run-config"
KEPT_BY_DESIGN = "engine-evidence"  # a detection's opaque evidence is stored with the attempt and never returned


def marker(surface: str) -> str:
    return f"{PREFIX}-{surface}-4e1c"


def marked_workflow() -> bytes:
    document: dict[str, Any] = workflow_document()
    document["nodes"][0]["title"] = SLOT
    document["nodes"][1]["widgets_values"] = [marker("workflow-widget")]
    document["nodes"][1]["properties"] = {"note": marker("workflow-property")}
    document["extra"] = {"note": marker("workflow-extra")}
    return json.dumps(document).encode()


def marked_project(baseline: BaselineProject, **changes: object) -> str:
    """The project's reference, workflow and run config carry markers; the committed version is returned."""
    folder = baseline.path / ".git" / "trellis-studio" / "references" / REFERENCE
    (folder / "media").write_bytes(PNG + marker("reference-bytes").encode())
    stored = json.loads((folder / "reference.json").read_text())
    stored["reference"]["filename"] = f"{marker('reference-filename')}.png"
    (folder / "reference.json").write_text(json.dumps(stored))
    config = complete_run_config(constraints=[marker("run-config-constraint")], **changes)
    return baseline.commit(config, marked_workflow())


class Surfaces:
    """Everything a flow lets the studio say, collected as it happens."""

    def __init__(self, studio: TestClient) -> None:
        self.studio = studio
        self.responses: list[tuple[str, str]] = []

    def keep(self, label: str, response: Response) -> Response:
        text = response.content.decode("latin-1") + str(dict(response.headers))
        self.responses.append((f"{label} -> {response.status_code}", text))
        return response

    def get(self, path: str) -> Response:
        return self.keep(f"GET {path}", self.studio.get(path))

    def approve(self, version: str) -> Response:
        return self.keep("POST approvals", approve(self.studio, version))

    def run_again(self, attempt_id: str) -> Response:
        return self.keep("POST run-again", run_again(self.studio, attempt_id))

    def read_everything(self, attempt_id: str, slots: int = 1) -> None:
        self.get(RUN_CONFIG)
        self.get(f"{ATTEMPT}/{attempt_id}")
        for number in range(1, slots + 1):
            self.get(f"{ATTEMPT}/{attempt_id}/outputs/output-{number}/image")

    def await_state(self, attempt_id: str, state: str) -> dict[str, Any]:
        def reached() -> bool:
            return bool(self.get(f"{ATTEMPT}/{attempt_id}").json().get("state") == state)

        wait_until(reached, f"the attempt to be {state}")
        body: dict[str, Any] = self.get(f"{ATTEMPT}/{attempt_id}").json()
        return body


def assert_trusted_values_absent(
    surfaces: Surfaces, project: Path, log: str, attempts: list[str]
) -> None:
    """No marker in any response or log line, and none but the stored evidence in anything Trellis wrote."""
    assert surfaces.responses, "the flow read nothing"
    for label, text in surfaces.responses:
        assert PREFIX not in text, f"{label} carries a trusted value"
    assert PREFIX not in log, "a log line carries a trusted value"
    for attempt_id in attempts:
        for text in engine_text_anywhere_trellis_wrote(project, attempt_id):
            assert PREFIX not in text.replace(marker(KEPT_BY_DESIGN), ""), "an attempt record carries a trusted value"


def taint(run_dir: Path, *files: str) -> None:
    """Add free text to the engine's own files, as an engine with a chatty failure would write it."""
    for name in files:
        path = run_dir / name
        report = json.loads(path.read_text())
        report["message"] = marker(f"engine-{name.split('.')[0]}")
        report["note"] = marker(f"engine-{name.split('.')[0]}-note")
        for output in report.get("outputs", []):
            output["message"] = marker(f"engine-{name.split('.')[0]}-output")
            output["note"] = marker(f"engine-{name.split('.')[0]}-output-note")
        path.write_text(json.dumps(report))


def talk(studio: TestClient, agent: FakeAgent) -> None:
    """A conversation whose text and a reply that crashed with raw runner text are all trusted content."""
    converse(studio, agent, 1, marker("thread-message"), marker("thread-reply"))
    assert studio.post(f"{THREAD}/messages", json={"text": marker("thread-second-message")}).status_code == 202
    agent.reply(2).crash(RuntimeError(marker("thread-raw-error")))
    wait_until(lambda: studio.get(THREAD).json()["entries"][-1]["state"] == "failed", "the reply to fail")


def test_a_finished_attempt_carries_no_trusted_value_in_any_response_log_or_record_and_its_position_is_a_revision(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.report(outputs=[{"detections": [{"element": "watermark", "evidence": marker(KEPT_BY_DESIGN)}]}])
    version = marked_project(baseline)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        talk(studio, agent)
        seen = Surfaces(studio)
        started = seen.approve(version).json()
        attempt_id = started["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        await_status(launch.run_dir, state="succeeded")
        taint(launch.run_dir, "manifest.json", "status.json")
        finished = seen.await_state(attempt_id, "complete")
        seen.read_everything(attempt_id)
        seen.approve(version)
        assert error_kind(seen.run_again(attempt_id)) == "attempt_not_failed"

    assert_trusted_values_absent(seen, baseline.path, caplog.text, [attempt_id])
    assert started["conversation_position"]["kind"] == "at_revision"  # the thread was read, text and all
    assert finished["result"]["conversation_position"] == started["conversation_position"]


def test_a_failed_attempt_and_the_run_again_after_it_carry_no_trusted_value(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.report(ending="failed")
    version = marked_project(baseline)
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        talk(studio, agent)
        seen = Surfaces(studio)
        first = seen.approve(version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        await_status(launch.run_dir, state="failed")
        taint(launch.run_dir, "status.json")
        assert seen.await_state(first, "complete")["failed"] is True
        seen.read_everything(first)

        engine.report()
        second = seen.run_again(first)
        assert second.status_code == 200
        seen.run_again(first)
        seen.await_state(second.json()["attempt_id"], "complete")
        seen.read_everything(second.json()["attempt_id"])

    assert_trusted_values_absent(seen, baseline.path, caplog.text, [first, second.json()["attempt_id"]])
    assert second.json()["conversation_position"]["kind"] == "at_revision"


def test_an_interrupted_attempt_and_the_run_again_after_it_carry_no_trusted_value(
    baseline: BaselineProject,
    engine: SubstituteEngine,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.DEBUG)
    allow_outputs(2, monkeypatch)
    engine.report(crash_after=1)
    version = marked_project(baseline, budget={"seeds": [11, 22], "output_count": 2})
    agent = FakeAgent()
    with open_studio(baseline.path, engine, agent=agent) as studio:
        talk(studio, agent)
        seen = Surfaces(studio)
        first = seen.approve(version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        await_status(launch.run_dir, state="running", completed=1)
        taint(launch.run_dir, "status.json")
        engine.release_exit()
        assert engine.await_exit(first) == 1
        assert seen.await_state(first, "interrupted")["state"] == "interrupted"
        seen.read_everything(first, slots=2)

        engine.report()
        second = seen.run_again(first)
        assert second.status_code == 200
        seen.await_state(second.json()["attempt_id"], "complete")
        seen.read_everything(second.json()["attempt_id"], slots=2)

    assert_trusted_values_absent(seen, baseline.path, caplog.text, [first, second.json()["attempt_id"]])


@pytest.mark.parametrize("damaged", ["manifest.json", "status.json"])
def test_a_malformed_engine_file_of_a_live_engine_is_a_failure_that_repeats_none_of_it(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, damaged: str
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.linger_after_finishing()  # the process stays alive, so the unreadable file is a failure and not a death
    engine.report(ending="failed" if damaged == "status.json" else None)
    version = marked_project(baseline)
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempt_id = seen.approve(version).json()["attempt_id"]
        (launch,) = engine.await_launches(1)
        engine.release_render()
        await_status(launch.run_dir, state="failed" if damaged == "status.json" else "succeeded")
        (launch.run_dir / damaged).write_text(f'{{"state": "{marker("engine-garbage")}", "outputs": [ {marker("x")}')
        response = seen.get(f"{ATTEMPT}/{attempt_id}")
        seen.get(RUN_CONFIG)
        retried = seen.run_again(attempt_id)
        engine.release_exit()

    assert (response.status_code, error_kind(response)) == (502, "engine_report_malformed")
    assert retried.status_code == 502
    assert json.loads(record_of(baseline, attempt_id).read_text())["state"] == "running"
    assert_trusted_values_absent(seen, baseline.path, caplog.text, [attempt_id])


def test_an_engine_that_cannot_start_is_reported_without_repeating_what_the_runner_said(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.command = [str(tmp_path / marker("no-such-engine"))]
    version = marked_project(baseline)
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        response = seen.approve(version)
        seen.get(RUN_CONFIG)

    assert (response.status_code, error_kind(response)) == (502, "engine_unavailable")
    assert_trusted_values_absent(seen, baseline.path, caplog.text, [])


COMFYUI_FAILURES: dict[str, Callable[[httpx.Request], httpx.Response]] = {
    "an error status with a body": lambda _: httpx.Response(500, text=f"Traceback ... {marker('comfyui-body')}"),
    "a body that is not JSON": lambda _: httpx.Response(200, text=f"<html>{marker('comfyui-body')}</html>"),
    "a body that is not a catalogue": lambda _: httpx.Response(200, json=[marker("comfyui-body")]),
}


class FakeComfyUI:
    """ComfyUI at its HTTP boundary, answering the node list well until the test makes it fail."""

    def __init__(self) -> None:
        self.failure: Callable[[httpx.Request], httpx.Response] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.failure is not None:
            return self.failure(request)
        catalogue: dict[str, dict[str, object]] = {name: {} for name in INSTALLED}
        catalogue[marker("comfyui-node-type")] = {}
        return httpx.Response(200, json=catalogue)


@pytest.mark.parametrize("failure", COMFYUI_FAILURES)
def test_a_comfyui_failure_at_approval_or_run_again_carries_no_part_of_its_response(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture, failure: str
) -> None:
    caplog.set_level(logging.DEBUG)
    engine.report(ending="failed")
    version = marked_project(baseline)
    comfyui = FakeComfyUI()
    inspector = ComfyUIInspector("http://comfyui.test:8188", httpx.MockTransport(comfyui))
    with open_studio(baseline.path, engine, node_types=inspector) as studio:
        seen = Surfaces(studio)
        comfyui.failure = COMFYUI_FAILURES[failure]
        refused = seen.approve(version)
        seen.get(RUN_CONFIG)

        comfyui.failure = None
        first = seen.approve(version).json()["attempt_id"]
        engine.await_launches(1)
        engine.release_render()
        seen.await_state(first, "complete")
        seen.read_everything(first)
        comfyui.failure = COMFYUI_FAILURES[failure]
        again = seen.run_again(first)
        seen.get(RUN_CONFIG)
        seen.get(f"{ATTEMPT}/{first}")

    assert (refused.status_code, error_kind(refused)) == (502, "comfyui_unreachable")
    assert (again.status_code, error_kind(again)) == (502, "comfyui_unreachable")
    assert_trusted_values_absent(seen, baseline.path, caplog.text, [first])


def test_an_unreadable_thread_refuses_a_launch_without_repeating_what_the_thread_held(
    baseline: BaselineProject, engine: SubstituteEngine, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    version = marked_project(baseline)
    turns = baseline.path / ".git" / "trellis-studio" / "threads" / "integration" / "turns.jsonl"
    turns.parent.mkdir(parents=True)
    turns.write_text(f'{{"kind": "operator_message", "text": "{marker("thread-damaged")}"\n')
    with open_studio(baseline.path, engine, agent=FakeAgent()) as studio:
        seen = Surfaces(studio)
        response = seen.approve(version)
        seen.get(RUN_CONFIG)

    assert (response.status_code, error_kind(response)) == (500, "thread_unreadable")
    assert engine.launch_count() == 0
    assert_trusted_values_absent(seen, baseline.path, caplog.text, [])


def test_the_marker_helpers_would_notice_a_leak(baseline: BaselineProject, engine: SubstituteEngine) -> None:
    """A guard on the guard: a response that carried a marker, or a record that did, fails the check."""
    version = marked_project(baseline)
    with open_studio(baseline.path, engine) as studio:
        seen = Surfaces(studio)
        attempt_id = seen.approve(version).json()["attempt_id"]
        engine.await_launches(1)
        engine.release_render()
        await_complete(studio, attempt_id)
        seen.keep("a response that repeats an engine note", Response(200, text=marker("engine-status")))
        record_of(baseline, attempt_id).with_name("stray.txt").write_text(marker("engine-manifest"))

        with pytest.raises(AssertionError, match="repeats an engine note"):
            assert_trusted_values_absent(seen, baseline.path, "", [])
        seen.responses.clear()
        seen.get(RUN_CONFIG)
        with pytest.raises(AssertionError, match="attempt record carries"):
            assert_trusted_values_absent(seen, baseline.path, "", [attempt_id])

