"""Thread restore from a project-local SessionStore alone: the CLI's own config dir is thrown away between runs."""
import asyncio, os, sys, shutil, tempfile, uuid
from pathlib import Path
from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions, AssistantMessage, TextBlock, get_session_messages_from_store
from file_session_store import FileSessionStore
PROJ = Path(__file__).resolve().parent / "proj"
store = FileSessionStore(PROJ / ".git/trellis-studio/sessions")
SID = str(uuid.uuid4())
def o(cfg, **kw):
    return ClaudeAgentOptions(cwd=str(PROJ), tools=[], setting_sources=[], env={"CLAUDE_CONFIG_DIR": cfg}, session_store=store, session_store_flush="eager", max_turns=2, system_prompt="You are a terse test assistant.", **kw)
async def say(opts, text):
    async with ClaudeSDKClient(opts) as c:
        await c.query(text)
        async for m in c.receive_response():
            if isinstance(m, AssistantMessage): print("reply:", [b.text for b in m.content if isinstance(b, TextBlock)])
async def main():
    cfg1, cfg2 = tempfile.mkdtemp(prefix="cfg1-"), tempfile.mkdtemp(prefix="cfg2-")
    await say(o(cfg1, session_id=SID), "Remember the word HERON. Reply with just OK.")
    shutil.rmtree(cfg1)                                   # local transcript gone
    print("store history:", [(m.type) for m in await get_session_messages_from_store(store, SID, directory=str(PROJ))])
    await say(o(cfg2, resume=SID), "What word did I ask you to remember? One word.")   # fresh, empty config dir
    shutil.rmtree(cfg2)
    print("store history after:", len(await get_session_messages_from_store(store, SID, directory=str(PROJ))))
asyncio.run(main())
