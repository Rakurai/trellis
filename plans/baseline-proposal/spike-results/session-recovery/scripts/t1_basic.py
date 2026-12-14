import asyncio, sys
from claude_agent_sdk import ClaudeSDKClient, AssistantMessage, ResultMessage, SystemMessage, TextBlock
from common import *

async def main():
    CONFIG.mkdir(parents=True, exist_ok=True)
    async with ClaudeSDKClient(opts()) as c:
        await c.query("Remember the word PELICAN. Reply with just OK.")
        async for m in c.receive_response():
            print(type(m).__name__, repr(m)[:300])
asyncio.run(main())
