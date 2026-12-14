"""New process: list sessions, read history without a model call, then resume (1 call)."""
import asyncio, os, sys, json
sid = sys.argv[1]
from common import *
os.environ["CLAUDE_CONFIG_DIR"] = str(CONFIG)   # helpers read os.environ, not options.env
from claude_agent_sdk import ClaudeSDKClient, list_sessions, get_session_messages, AssistantMessage, TextBlock

print("list:", [(s.session_id, s.summary) for s in list_sessions(directory=str(PROJ))])
msgs = get_session_messages(sid, directory=str(PROJ))
print("history (no model call):", [(m.type, m.uuid[:8], m.message['content'] if isinstance(m.message['content'], str) else [b.get('text') for b in m.message['content']]) for m in msgs])
if len(sys.argv) > 2 and sys.argv[2] == "resume":
    async def main():
        async with ClaudeSDKClient(opts(resume=sid)) as c:
            await c.query("What word did I ask you to remember? One word.")
            async for m in c.receive_response():
                if isinstance(m, AssistantMessage):
                    print("resumed reply:", [b.text for b in m.content if isinstance(b, TextBlock)], "session", m.session_id if hasattr(m,'session_id') else '')
    asyncio.run(main())
