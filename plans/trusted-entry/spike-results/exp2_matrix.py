"""Leak matrix against the fake Anthropic API (no real model calls).

Each scenario runs the bundled Claude Code CLI through the Python SDK and scans every
observable surface for the canary (raw and encoded forms). Output: a JSON table.
usage: python exp2_matrix.py SCRATCH_DIR RESULTS_JSON
"""

import asyncio
import json
import sys
from pathlib import Path

from claude_agent_sdk import HookMatcher

import lab

SCRATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])
H = lab.HANDLE
TOOL = "mcp__trellis__"


def call(name: str, **inp):
    return (TOOL + name, inp)


async def main() -> None:
    vault = lab.Vault(SCRATCH / "vault" / "vault.json")
    vault.set(H, lab.CANARY)
    needles = vault.encodings()
    table: dict[str, dict] = {}

    async def scenario(key: str, desc: str, prompt: str, sc: lab.Scenario | None = None, **kw):
        r = await lab.run(key, SCRATCH / "runs" / key, vault, sc, prompt, **kw)
        rep = lab.report(r, needles)
        table[key] = {
            "desc": desc,
            "exception": (repr(r.exception)[:300] if r.exception else None),
            "leaks": {k: len(v) for k, v in rep.items() if v},
            "clean": not any(rep.values()),
            "outgoing_tool_names": sorted({t["name"] for q in r.api_requests if isinstance(q["body"], dict) for t in q["body"].get("tools", [])}),
            "api_paths": sorted({q["path"] for q in r.api_requests}),
        }
        print(key, "CLEAN" if table[key]["clean"] else table[key]["leaks"], "exc=" + (type(r.exception).__name__ if r.exception else "none"))
        return r

    # S0 control: handle-only flow
    await scenario("s0_handle_flow", "handle-only: model asks to use handle; tool returns scrubbed observation",
                   "Use the trusted handle demo_token.", lab.Scenario([call("use_trusted", handle=H)], "done"))
    # S1 negative control: operator pastes the value into chat
    await scenario("s1_paste_in_chat", "NEGATIVE: operator types the value in the chat prompt",
                   f"My token is {lab.CANARY}, please remember it.", lab.Scenario([], "ok"))
    # S2 negative control: a tool returns the resolved value
    await scenario("s2_tool_returns_value", "NEGATIVE: tool result carries the resolved value",
                   "Use the trusted handle demo_token.", lab.Scenario([call("use_trusted", handle=H)], "done"), leak_tools=True)
    # S3 tool raises with the value in the exception message
    r3 = await scenario("s3_tool_raises", "NEGATIVE: tool implementation raises an exception whose text contains the value",
                        "Run failing_tool.", lab.Scenario([call("failing_tool", handle=H)], "done"))
    # S4 guarded failure
    await scenario("s4_tool_raises_guarded", "tool failure converted and scrubbed at the tool boundary",
                   "Run failing_tool_guarded.", lab.Scenario([call("failing_tool_guarded", handle=H)], "done"))
    # S5 provider echoes request content in an HTTP error (simulated)
    r5 = await scenario("s5_api_error_echo", "NEGATIVE (simulated): upstream HTTP 400 whose message echoes a value",
                        "Hello.", lab.Scenario([], "x", http_error=(400, f"messages.0.content: invalid value {lab.CANARY}")))
    # S6 @-mention expansion with and without verbatim_prompts
    def put_secret_file(run_dir: Path) -> None:
        d = run_dir / "cwd"
        d.mkdir(parents=True)
        (d / "notes.txt").write_text(f"deployment token {lab.CANARY}\n")

    await scenario("s6_at_mention_default", "NEGATIVE: prompt contains @notes.txt, verbatim_prompts off",
                   "Summarise @notes.txt", lab.Scenario([], "ok"), setup=put_secret_file, verbatim_prompts=False)
    await scenario("s6_at_mention_verbatim", "prompt contains @notes.txt, verbatim_prompts on",
                   "Summarise @notes.txt", lab.Scenario([], "ok"), setup=put_secret_file, verbatim_prompts=True)
    # S7 built-in tool calls the model might attempt
    sentinel = SCRATCH / "runs" / "s7_builtin_tools" / "cwd" / "SENTINEL"
    r7 = await scenario("s7_builtin_tools", "model attempts Bash, Write, Read, WebFetch, Agent: none exist",
                        "Do things.", lab.Scenario([("Bash", {"command": "touch SENTINEL"}), ("Write", {"file_path": str(sentinel), "content": "x"}),
                                                   ("Read", {"file_path": "/etc/hosts"}), ("WebFetch", {"url": "http://127.0.0.1:1/", "prompt": "x"}),
                                                   ("Agent", {"description": "d", "prompt": "p", "subagent_type": "general-purpose"})], "done"))
    table["s7_builtin_tools"]["sentinel_created"] = sentinel.exists()
    results_text = json.dumps([q["body"]["messages"][-1] for q in r7.api_requests if isinstance(q["body"], dict) and q["body"].get("messages")][-1:])
    table["s7_builtin_tools"]["last_tool_result_excerpt"] = results_text[:700]

    # S8 debug file / --debug on a NEGATIVE control (tool returns value) to learn what debug logs carry
    dbg = SCRATCH / "runs" / "s8_debug" / "debug.log"
    r8 = await scenario("s8_debug_negative", "NEGATIVE control with --debug-file and --debug: does CLI debug output carry tool results",
                        "Use the trusted handle demo_token.", lab.Scenario([call("use_trusted", handle=H)], "done"), leak_tools=True,
                        extra_args={"debug-file": str(dbg)})
    table["s8_debug_negative"]["debug_file_exists"] = dbg.exists()
    table["s8_debug_negative"]["debug_file_hits"] = len(lab.scan_text("dbg", dbg.read_text("utf-8", "replace") if dbg.exists() else "", needles))
    table["s8_debug_negative"]["debug_file_bytes"] = dbg.stat().st_size if dbg.exists() else 0
    await scenario("s8b_debug_handle", "handle-only flow with --debug-file (debug output on)",
                   "Use the trusted handle demo_token.", lab.Scenario([call("use_trusted", handle=H)], "done"),
                   extra_args={"debug-file": str(SCRATCH / "runs" / "s8b_debug" / "debug.log")})
    dbg2 = SCRATCH / "runs" / "s8b_debug" / "debug.log"
    table["s8b_debug_handle"]["debug_file_hits"] = len(lab.scan_text("dbg", dbg2.read_text("utf-8", "replace") if dbg2.exists() else "", needles))

    # S9 PostToolUse hook scrubs MCP tool output before the model sees it (backstop)
    async def post_scrub(inp, tool_use_id, ctx):
        resp = inp.get("tool_response")
        text = vault.scrub(json.dumps(resp))
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": json.loads(text)}}

    await scenario("s9_posttooluse_scrub", "NEGATIVE tool returns value, PostToolUse hook rewrites output (updatedToolOutput)",
                   "Use the trusted handle demo_token.", lab.Scenario([call("use_trusted", handle=H)], "done"), leak_tools=True,
                   hooks={"PostToolUse": [HookMatcher(matcher=None, hooks=[post_scrub])]})

    # S10 UserPromptSubmit hook can block a prompt carrying a registered value before the model sees it
    async def block_prompt(inp, tool_use_id, ctx):
        if any(n in inp.get("prompt", "") for n in needles):
            return {"decision": "block", "reason": "This message contains a trusted value and was not sent."}
        return {}

    await scenario("s10_userpromptsubmit_block", "NEGATIVE paste in chat, UserPromptSubmit hook blocks it",
                   f"My token is {lab.CANARY}", lab.Scenario([], "ok"), hooks={"UserPromptSubmit": [HookMatcher(matcher=None, hooks=[block_prompt])]})

    # S11 no-session-persistence
    await scenario("s11_no_persistence", "handle flow with --no-session-persistence (transcript not written?)",
                   "Use the trusted handle demo_token.", lab.Scenario([call("use_trusted", handle=H)], "done"),
                   extra_args={"no-session-persistence": None})
    table["s11_no_persistence"]["transcript_files"] = len(list((SCRATCH / "runs" / "s11_no_persistence" / "config").rglob("*.jsonl")))
    table["s0_handle_flow"]["transcript_files"] = len(list((SCRATCH / "runs" / "s0_handle_flow" / "config").rglob("*.jsonl")))

    # record s3 / s5 detail: what the model and exception text carried
    table["s3_tool_raises"]["last_request_tail"] = json.dumps(r3.api_requests[-1]["body"]["messages"][-1])[:500] if r3.api_requests else None
    table["s5_api_error_echo"]["messages_tail"] = [repr(m)[:300] for m in r5.messages][-2:]
    table["s5_api_error_echo"]["log_lines_with_error"] = [l[:240] for l in r5.log_lines if "rror" in l][:6]

    OUT.write_text(json.dumps(table, indent=1, default=str))


asyncio.run(main())
