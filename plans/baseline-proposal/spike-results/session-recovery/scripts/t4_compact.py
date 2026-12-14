"""Compact a thread, then compare SDK history reader vs raw JSONL, then resume and ask."""
import asyncio, os, sys, json, glob
from common import *
os.environ["CLAUDE_CONFIG_DIR"] = str(CONFIG)
from claude_agent_sdk import ClaudeSDKClient, get_session_messages, AssistantMessage, TextBlock
sid = sys.argv[1]
def brief(m):
    c = m.message["content"]
    t = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c if isinstance(b, dict))
    return (m.type, m.uuid[:8], t[:90].replace("\n", " "))
def raw():
    f = glob.glob(str(CONFIG / "projects/*" / f"{sid}.jsonl"))[0]
    rows = [json.loads(l) for l in open(f)]
    return [r for r in rows if r.get("type") in ("user", "assistant") and not r.get("isMeta")], rows
before = get_session_messages(sid)
print("BEFORE sdk:", len(before)); [print("  ", brief(m)) for m in before]
async def main():
    async with ClaudeSDKClient(opts(resume=sid)) as c:
        await c.query("/compact")
        async for m in c.receive_response():
            print("compact msg:", type(m).__name__, repr(m)[:160])
    async with ClaudeSDKClient(opts(resume=sid)) as c:
        await c.query("What word did I ask you to remember at the start? One word.")
        async for m in c.receive_response():
            if isinstance(m, AssistantMessage): print("post-compact reply:", [b.text for b in m.content if isinstance(b, TextBlock)], m.session_id if hasattr(m,'session_id') else '')
asyncio.run(main())
after = get_session_messages(sid)
print("AFTER sdk:", len(after)); [print("  ", brief(m)) for m in after]
ents, rows = raw()
print("AFTER raw user/assistant entries:", len(ents), "all rows", len(rows))
for r in rows:
    if r.get("subtype") == "compact_boundary" or r.get("isCompactSummary"):
        print("  boundary/summary row:", {k: (str(v)[:80]) for k, v in r.items() if k in ("type","subtype","isCompactSummary","parentUuid","logicalParentUuid","uuid","sessionId","compactMetadata")})
