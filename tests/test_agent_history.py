"""The first query of a session: the branch the agent is on, the prior turns of a rebuilt session, then the message."""

from pathlib import Path

from trellis_studio.agent.operations import NoOperations
from trellis_studio.agent.prompt import render_query
from trellis_studio.agent.runtime import PriorAgentReply, PriorOperatorMessage, PriorTurn, ReplyRequest


def render(text: str, history: tuple[PriorTurn, ...]) -> str:
    request = ReplyRequest(
        text=text,
        session_id="s",
        resume=False,
        state_dir=Path("/unused"),
        operations=NoOperations(),
        branch="red-tint",
        history=history,
    )
    return render_query(request)


def test_with_no_prior_turns_the_query_is_the_branch_and_exactly_the_operators_message() -> None:
    rendered = render("Try red", ())

    assert "red-tint" in rendered and rendered.endswith("Try red")
    assert "Earlier" not in rendered


def test_prior_turns_come_first_in_order_with_the_message_last_and_only_a_cut_off_reply_is_labelled() -> None:
    history = (
        PriorOperatorMessage("Make it brighter"),
        PriorAgentReply("Brighter it is.", cut_off=False),
        PriorOperatorMessage("Describe it"),
        PriorAgentReply("Par", cut_off=True),
    )

    rendered = render("Try red", history)

    order = [rendered.index(text) for text in ("Make it brighter", "Brighter it is.", "Describe it", "Par", "Try red")]
    assert order == sorted(order)
    completed, cut = rendered[: rendered.index("Describe it")], rendered[rendered.index("Describe it") :]
    assert "cut off" not in completed.lower()
    assert "cut off" in cut.lower()
