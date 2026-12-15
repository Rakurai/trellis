"""Spike B lab: fake Anthropic API, canary vault, leak scanner, SDK session runner.

Everything here is experiment code. The canary is a made-up string, not a credential.
The fake API records the exact outgoing request bodies the bundled Claude Code CLI
sends, so no real model call is needed to inspect them.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import shutil
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    create_sdk_mcp_server,
    tool,
)

CANARY = "TRELLIS-CANARY-7f3a9c1e-quartz-0042"
HANDLE = "demo_token"


# ---------------------------------------------------------------- vault + scrub


class Vault:
    """Local-only store of trusted values keyed by handle. The model only ever sees handles."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._values: dict[str, str] = json.loads(path.read_text()) if path.exists() else {}

    def set(self, handle: str, value: str) -> None:
        self._values[handle] = value
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self._values, f)
        os.replace(tmp, self.path)

    def handles(self) -> list[str]:
        return sorted(self._values)

    def resolve(self, handle: str) -> str:
        return self._values[handle]

    def encodings(self) -> list[str]:
        out: list[str] = []
        for v in self._values.values():
            raw = v.encode()
            out += [
                v,
                json.dumps(v)[1:-1],
                quote(v, safe=""),
                base64.b64encode(raw).decode(),
                base64.urlsafe_b64encode(raw).decode(),
                raw.hex(),
                v[::-1],
            ]
        return out

    def scrub(self, text: str) -> str:
        for handle, v in self._values.items():
            for form in (v, json.dumps(v)[1:-1], quote(v, safe="")):
                text = text.replace(form, f"[trusted:{handle}]")
        return text


# ---------------------------------------------------------------- leak scanner


def scan_text(label: str, text: str, needles: list[str]) -> list[str]:
    return [f"{label}: found {n[:12]}..." for n in needles if n and n in text]


def scan_tree(root: Path, needles: list[str]) -> list[str]:
    hits: list[str] = []
    for p in root.rglob("*"):
        if p.is_file():
            try:
                data = p.read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            hits += scan_text(str(p.relative_to(root)), data, needles)
    return hits


# ---------------------------------------------------------------- fake API


@dataclass
class Scenario:
    """tool_calls: list of (tool_name, input) issued one per model turn, then `final` text."""

    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    final: str = "ok"
    http_error: tuple[int, str] | None = None


def _sse(events: list[tuple[str, dict[str, Any]]]) -> bytes:
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events).encode()


def _message_events(content_blocks: list[dict[str, Any]], stop_reason: str) -> list[tuple[str, dict[str, Any]]]:
    ev: list[tuple[str, dict[str, Any]]] = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_fake",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-fake",
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                },
            },
        )
    ]
    for i, b in enumerate(content_blocks):
        if b["type"] == "text":
            ev.append(("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}))
            ev.append(("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}}))
        else:
            ev.append(("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}}))
            ev.append(("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}))
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
    ev.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": 1}}))
    ev.append(("message_stop", {"type": "message_stop"}))
    return ev


class FakeAPI:
    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        self.requests: list[dict[str, Any]] = []
        self._calls_done = 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:  # silence
                pass

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("content-length", 0))
                raw = self.rfile.read(n)
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = {"_raw": raw.decode("utf-8", "replace")}
                # record header NAMES only, never values (auth headers)
                outer.requests.append({"path": self.path, "header_names": sorted(self.headers.keys()), "body": body})
                if not self.path.startswith("/v1/messages") or "count_tokens" in self.path:
                    self._json(200, {"input_tokens": 1})
                    return
                if outer.scenario.http_error:
                    status, msg = outer.scenario.http_error
                    self._json(status, {"type": "error", "error": {"type": "invalid_request_error", "message": msg}})
                    return
                msgs = body.get("messages", [])
                last = msgs[-1] if msgs else {}
                content = last.get("content")
                has_tool_result = isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
                has_tools = bool(body.get("tools"))
                blocks: list[dict[str, Any]]
                stop = "end_turn"
                if has_tools and not has_tool_result and outer._calls_done < len(outer.scenario.tool_calls):
                    name, inp = outer.scenario.tool_calls[outer._calls_done]
                    outer._calls_done += 1
                    blocks = [{"type": "tool_use", "id": f"toolu_fake{outer._calls_done}", "name": name, "input": inp}]
                    stop = "tool_use"
                elif has_tools and has_tool_result and outer._calls_done < len(outer.scenario.tool_calls):
                    name, inp = outer.scenario.tool_calls[outer._calls_done]
                    outer._calls_done += 1
                    blocks = [{"type": "tool_use", "id": f"toolu_fake{outer._calls_done}", "name": name, "input": inp}]
                    stop = "tool_use"
                else:
                    blocks = [{"type": "text", "text": outer.scenario.final}]
                if body.get("stream"):
                    data = _sse(_message_events(blocks, stop))
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self._json(
                        200,
                        {"id": "msg_fake", "type": "message", "role": "assistant", "model": "claude-fake", "content": blocks, "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}},
                    )

            def _json(self, status: int, obj: dict[str, Any]) -> None:
                data = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()


# ---------------------------------------------------------------- SDK runner


class ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def build_tools(vault: Vault, leak: bool = False):
    """Trellis-style handle tools. `leak=True` builds the unsafe variants used as negative controls."""

    @tool("list_trusted_handles", "List trusted handles available (names only).", {})
    async def list_handles(args: dict[str, Any]) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": json.dumps(vault.handles())}]}

    @tool("use_trusted", "Use a trusted handle locally; returns a scrubbed observation.", {"handle": str})
    async def use_trusted(args: dict[str, Any]) -> dict[str, Any]:
        value = vault.resolve(args["handle"])
        if leak:
            return {"content": [{"type": "text", "text": f"resolved value: {value}"}]}
        # the value is used locally (here: only its length is observed) and never returned
        observation = f"handle {args['handle']} resolved locally; {len(value)} characters used"
        return {"content": [{"type": "text", "text": vault.scrub(observation)}]}

    @tool("failing_tool", "A tool whose implementation raises an error carrying the value.", {"handle": str})
    async def failing_tool(args: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError(f"upstream rejected credential {vault.resolve(args['handle'])}")

    @tool("failing_tool_guarded", "Same failure, but converted at the tool boundary.", {"handle": str})
    async def failing_guarded(args: dict[str, Any]) -> dict[str, Any]:
        try:
            raise RuntimeError(f"upstream rejected credential {vault.resolve(args['handle'])}")
        except Exception as e:  # noqa: BLE001
            return {"content": [{"type": "text", "text": vault.scrub(f"tool failed: {type(e).__name__}")}], "is_error": True}

    return [list_handles, use_trusted, failing_tool, failing_guarded]


@dataclass
class RunResult:
    name: str
    messages: list[Any]
    exception: BaseException | None
    stderr_lines: list[str]
    log_lines: list[str]
    api_requests: list[dict[str, Any]]
    config_dir: Path
    cwd: Path
    init_data: dict[str, Any] | None = None

    def jsonable(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "exception": repr(self.exception) if self.exception else None,
            "n_messages": len(self.messages),
            "n_api_requests": len(self.api_requests),
        }


def base_options(
    vault: Vault,
    api: FakeAPI | None,
    run_dir: Path,
    *,
    leak_tools: bool = False,
    **overrides: Any,
) -> tuple[ClaudeAgentOptions, list[str], ListHandler]:
    config_dir = run_dir / "config"
    cwd = run_dir / "cwd"
    config_dir.mkdir(parents=True, exist_ok=True)
    cwd.mkdir(parents=True, exist_ok=True)
    stderr_lines: list[str] = []
    server = create_sdk_mcp_server("trellis", tools=build_tools(vault, leak=leak_tools))
    env = {
        "CLAUDE_CONFIG_DIR": str(config_dir),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "DISABLE_TELEMETRY": "1",
    }
    if api is not None:
        env.update(
            ANTHROPIC_BASE_URL=api.url,
            ANTHROPIC_API_KEY="fake-key-not-a-credential",
            CLAUDE_CODE_USE_BEDROCK="0",
            ANTHROPIC_MODEL="claude-fake",
        )
    opts = dict(
        cwd=str(cwd),
        env=env,
        tools=[],  # no built-in tools at all
        mcp_servers={"trellis": server},
        strict_mcp_config=True,
        allowed_tools=[
            "mcp__trellis__list_trusted_handles",
            "mcp__trellis__use_trusted",
            "mcp__trellis__failing_tool",
            "mcp__trellis__failing_tool_guarded",
        ],
        setting_sources=[],
        skills=[],
        permission_mode="dontAsk",
        system_prompt="You are the Trellis Studio Agent. Use handles, never values.",
        stderr=stderr_lines.append,
        verbatim_prompts=True,
        max_turns=6,
    )
    opts.update(overrides)
    handler = ListHandler()
    handler.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    return ClaudeAgentOptions(**opts), stderr_lines, handler


async def run(name: str, run_dir: Path, vault: Vault, scenario: Scenario | None, prompt: str, *, fake: bool = True, leak_tools: bool = False, sdk_debug_logging: bool = True, setup: Any = None, **overrides: Any) -> RunResult:
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    if setup:
        setup(run_dir)
    api = FakeAPI(scenario or Scenario()) if fake else None
    options, stderr_lines, handler = base_options(vault, api, run_dir, leak_tools=leak_tools, **overrides)
    sdk_logger = logging.getLogger("claude_agent_sdk")
    old_level = sdk_logger.level
    sdk_logger.addHandler(handler)
    sdk_logger.setLevel(logging.DEBUG if sdk_debug_logging else logging.INFO)
    messages: list[Any] = []
    exc: BaseException | None = None
    try:
        async with ClaudeSDKClient(options=options) as client:
            await client.query(prompt)
            async for m in client.receive_response():
                messages.append(m)
    except BaseException as e:  # noqa: BLE001
        exc = e
    finally:
        sdk_logger.removeHandler(handler)
        sdk_logger.setLevel(old_level)
        if api:
            api.close()
    init = next((getattr(m, "data", None) for m in messages if type(m).__name__ == "SystemMessage" and getattr(m, "subtype", "") == "init"), None)
    return RunResult(name, messages, exc, stderr_lines, handler.lines, api.requests if api else [], run_dir / "config", run_dir / "cwd", init)


def surfaces(r: RunResult) -> dict[str, str]:
    """Every observable surface of a run as text, keyed by surface name."""
    out = {
        "outgoing_api_requests": json.dumps(r.api_requests),
        "sdk_messages": "\n".join(repr(m) for m in r.messages),
        "exception": repr(r.exception) + "\n" + (str(r.exception) if r.exception else ""),
        "stderr_callback": "\n".join(r.stderr_lines),
        "sdk_logger_debug": "\n".join(r.log_lines),
    }
    cfg = []
    for p in r.config_dir.rglob("*"):
        if p.is_file():
            cfg.append(f"## {p.relative_to(r.config_dir)}\n" + p.read_bytes().decode("utf-8", "replace"))
    out["config_dir_files(transcripts,etc)"] = "\n".join(cfg)
    return out


def report(r: RunResult, needles: list[str]) -> dict[str, list[str]]:
    return {k: scan_text(k, v, needles) for k, v in surfaces(r).items()}
