"""Project moved to a different path: does the thread restore?"""
import asyncio, os, sys
from pathlib import Path
from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions, list_sessions, get_session_messages, AssistantMessage, TextBlock
sid = sys.argv[1]; fix = len(sys.argv) > 2
MOVED = Path(__file__).resolve().parent / "proj_moved"
CONFIG = MOVED / ".git/trellis-studio/claude"
os.environ["CLAUDE_CONFIG_DIR"] = str(CONFIG)
if fix:
    # mitigation: re-key the transcript dir to the new cwd's sanitized name
    from claude_agent_sdk._internal.sessions import _sanitize_path
    projects = CONFIG / "projects"
    new = projects / _sanitize_path(str(MOVED.resolve()))
    for d in list(projects.iterdir()):
        if d != new and (d / f"{sid}.jsonl").exists():
            d.rename(new)
print("list:", [(s.session_id) for s in list_sessions(directory=str(MOVED))])
print("msgs:", len(get_session_messages(sid, directory=str(MOVED))))
async def main():
    o = ClaudeAgentOptions(cwd=str(MOVED), tools=[], setting_sources=[], env={"CLAUDE_CONFIG_DIR": str(CONFIG)}, resume=sid, max_turns=2)
    try:
        async with ClaudeSDKClient(o) as c:
            await c.query("What word did I ask you to remember? One word.")
            async for m in c.receive_response():
                if isinstance(m, AssistantMessage): print("reply:", [b.text for b in m.content if isinstance(b, TextBlock)])
                elif type(m).__name__=="ResultMessage": print("result is_error", m.is_error, m.errors, m.session_id)
    except Exception as e:
        print("EXC", type(e).__name__, str(e)[:300])
asyncio.run(main())
