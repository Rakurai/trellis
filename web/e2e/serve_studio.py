"""Serves the studio for the browser tests: the real application and routes, with a scripted Studio Agent for the model.

The agent answers every message by writing the open card from it: the message is the change and each attached file
goes in, not yet assigned to an input.
"""

import argparse
import re
from collections.abc import AsyncIterator

import uvicorn

from trellis_studio.agent.runtime import (
    AgentReply,
    AgentRuntime,
    Completed,
    ReplyEvent,
    ReplyRequest,
    SessionStarted,
    TextDelta,
)
from trellis_studio.app import create_app
from trellis_studio.settings import read_settings


class ScriptedReply:
    def __init__(self, request: ReplyRequest) -> None:
        self._request = request

    async def events(self) -> AsyncIterator[ReplyEvent]:
        yield SessionStarted()
        change, _, attached = self._request.text.partition("\n\n[Attached: ")
        files = [{"attachment_id": identifier, "input": None} for identifier in re.findall(r"[0-9a-f]{32}", attached)]
        card = {"kind": "change", "change": change, "context": "", "sample_count": None, "files": files, "rows": None}
        result = await self._request.operations.write_card(card)
        yield TextDelta("I wrote the card for you to submit." if not result.refused else str(result.content["message"]))
        yield Completed()

    async def interrupt(self) -> None:
        return None


class ScriptedAgent(AgentRuntime):
    async def start_reply(self, request: ReplyRequest) -> AgentReply:
        return ScriptedReply(request)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    app = create_app(agent=ScriptedAgent(), settings=read_settings())
    uvicorn.run(app, host="127.0.0.1", port=args.port, timeout_graceful_shutdown=2)


if __name__ == "__main__":
    main()
