"""Two threads (two clients) stream concurrently. Thread A is interrupted mid-reply while B keeps streaming.
Reply pumps run as background tasks that fill a buffer, so a consumer can detach and re-attach (client reconnect)."""
import asyncio, os, sys, json, time
from common import *
os.environ["CLAUDE_CONFIG_DIR"] = str(CONFIG)
from claude_agent_sdk import ClaudeSDKClient, StreamEvent, ResultMessage, AssistantMessage, TextBlock, get_session_messages

PROMPT = "Count from 1 to 150, one number per line, nothing else."
class Reply:
    def __init__(self, name, client):
        self.name, self.client, self.events, self.deltas, self.result, self.t0 = name, client, [], 0, None, time.time()
        self.cond = asyncio.Condition(); self.done = False; self.session = None
    async def pump(self):
        async for m in self.client.receive_response():
            async with self.cond:
                if isinstance(m, StreamEvent) and m.event.get("type") == "content_block_delta":
                    self.deltas += 1
                if isinstance(m, ResultMessage): self.result = m; self.session = m.session_id
                self.events.append(type(m).__name__); self.cond.notify_all()
        async with self.cond:
            self.done = True; self.cond.notify_all()
    async def wait_deltas(self, n):
        async with self.cond: await self.cond.wait_for(lambda: self.deltas >= n or self.done)

async def main():
    log = {}
    async with ClaudeSDKClient(opts(include_partial_messages=True)) as a, ClaudeSDKClient(opts(include_partial_messages=True)) as b:
        ra, rb = Reply("A", a), Reply("B", b)
        await a.query(PROMPT); await b.query(PROMPT)
        ta, tb = asyncio.create_task(ra.pump()), asyncio.create_task(rb.pump())
        await ra.wait_deltas(8)
        log["A_deltas_at_interrupt"] = ra.deltas; log["B_deltas_at_A_interrupt"] = rb.deltas
        t=time.time(); await a.interrupt(); await ta; log["A_interrupt_to_done_s"] = round(time.time()-t, 2)
        log["A_terminal_reason"] = ra.result.terminal_reason; log["A_subtype"] = ra.result.subtype; log["A_is_error"] = ra.result.is_error
        await tb
        log["B_terminal_reason"] = rb.result.terminal_reason; log["B_deltas_total"] = rb.deltas; log["B_is_error"] = rb.result.is_error
        log["A_session"], log["B_session"] = ra.session, rb.session
        # A is still usable: follow-up on the same client/thread.
        await a.query("Reply with the single word ALIVE.")
        txt = []
        async for m in a.receive_response():
            if isinstance(m, AssistantMessage): txt += [x.text for x in m.content if isinstance(x, TextBlock)]
            if isinstance(m, ResultMessage): log["A_followup_session_same"] = (m.session_id == ra.session)
        log["A_followup_text"] = txt
    for n, s in (("A", log["A_session"]), ("B", log["B_session"])):
        ms = get_session_messages(s)
        log[f"{n}_history"] = [(m.type, (m.message["content"] if isinstance(m.message["content"], str) else "".join(x.get("text", "") for x in m.message["content"]))[:40].replace("\n", "|")) for m in ms]
    print(json.dumps(log, indent=1))
asyncio.run(main())
