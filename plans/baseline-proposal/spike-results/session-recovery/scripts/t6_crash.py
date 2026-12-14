"""Backend dies (SIGKILL) mid-reply. Phase 'run' streams then kills itself; phase 'after' inspects and resumes."""
import asyncio, os, sys, json, signal, glob, subprocess
from common import *
os.environ["CLAUDE_CONFIG_DIR"] = str(CONFIG)
from claude_agent_sdk import ClaudeSDKClient, StreamEvent, ResultMessage, AssistantMessage, TextBlock, get_session_messages
SID = "9b3b0c2e-6a52-4d52-a1c1-3f1d5a7e2c10"
phase = sys.argv[1]
async def run():
    async with ClaudeSDKClient(opts(include_partial_messages=True, session_id=SID)) as c:
        await c.query("Count from 1 to 150, one number per line, nothing else.")
        n = 0
        async for m in c.receive_response():
            if isinstance(m, StreamEvent) and m.event.get("type") == "content_block_delta":
                n += 1
                if n == 6:
                    print("child pids before kill:", subprocess.run(["pgrep","-f",SID],capture_output=True,text=True).stdout.split(), flush=True)
                    os.kill(os.getpid(), signal.SIGKILL)
async def after():
    print("history after crash:", [(m.type, str(m.message["content"])[:50]) for m in get_session_messages(SID)])
    print("orphan processes:", subprocess.run(["pgrep","-f",SID],capture_output=True,text=True).stdout.split())
    async with ClaudeSDKClient(opts(resume=SID)) as c:
        await c.query("Reply with the single word RECOVERED.")
        async for m in c.receive_response():
            if isinstance(m, AssistantMessage): print("resume reply:", [b.text for b in m.content if isinstance(b, TextBlock)])
    print("history final:", [(m.type, str(m.message["content"])[:40].replace("\n","|")) for m in get_session_messages(SID)])
asyncio.run(run() if phase == "run" else after())
