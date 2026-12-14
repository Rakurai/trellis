"""The Claude Agent SDK adapter: every SDK type stays in this module."""

from collections.abc import Callable

from claude_agent_sdk import ClaudeAgentOptions

from trellis_studio.agent.runtime import AgentReply, AgentRuntime, FailureKind, ReplyEvent, ReplyRequest


def build_options(request: ReplyRequest, stderr: Callable[[str], None]) -> ClaudeAgentOptions:
    """The locked-down options for one reply, following the feature specification's agent configuration."""
    raise NotImplementedError("slice 58: agent adapter task")


def map_message(message: object) -> ReplyEvent | None:
    """Translate one SDK stream message into a reply event, or None when it carries nothing Trellis needs."""
    raise NotImplementedError("slice 58: agent adapter task")


def classify_exception(error: BaseException) -> FailureKind:
    """The failure kind for an SDK or process exception. Never carries the exception's text."""
    raise NotImplementedError("slice 58: agent adapter task")


class ClaudeAgentRuntime(AgentRuntime):
    """The real runtime, wired at the composition root. Routine tests never construct it."""

    async def start_reply(self, request: ReplyRequest) -> AgentReply:
        raise NotImplementedError("slice 58: agent adapter task")
