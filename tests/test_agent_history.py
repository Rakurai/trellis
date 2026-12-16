"""The agent module renders a fork's prior turns into the first query of a new session (slice #184, R2).

The typed input is `ReplyRequest.history`, a tuple of `PriorOperatorMessage(text)` and
`PriorAgentReply(text, cut_off, saved_versions)` in `trellis_studio.agent.runtime`, and
`trellis_studio.agent.prompt.render_query(request)` returns the text the adapter sends as the session's first query.
Those are new interfaces, resolved by name at run time so the checkers pass before they exist; these tests fail until
the first task adds them. They state the rendering's behavior and none of its wording beyond the words the
specification requires.
"""

from importlib import import_module
from pathlib import Path
from typing import Any

from trellis_studio.agent.runtime import ReplyRequest
from trellis_studio.agent.studio_operations import NoOperations

RUNTIME = "trellis_studio.agent.runtime"


def render(text: str, history: tuple[object, ...]) -> str:
    fields: dict[str, Any] = {
        "text": text,
        "session_id": "s",
        "resume": False,
        "state_dir": Path("/unused"),
        "operations": NoOperations(),
        "history": history,
    }
    rendered: str = import_module("trellis_studio.agent.prompt").render_query(ReplyRequest(**fields))
    return rendered


def test_no_prior_turns_send_exactly_the_operators_message() -> None:
    assert render("Try red", ()) == "Try red"


def test_prior_turns_come_first_in_order_with_the_message_last_and_only_a_cut_off_reply_is_labelled() -> None:
    runtime = import_module(RUNTIME)
    history = (
        runtime.PriorOperatorMessage("Make it brighter"),
        runtime.PriorAgentReply("Brighter it is.", cut_off=False, saved_versions=("a" * 40,)),
        runtime.PriorOperatorMessage("Describe it"),
        runtime.PriorAgentReply("Par", cut_off=True, saved_versions=()),
    )

    rendered = render("Try red", history)

    order = [rendered.index(text) for text in ("Make it brighter", "Brighter it is.", "Describe it", "Par", "Try red")]
    assert order == sorted(order)
    assert rendered.endswith("Try red")
    assert "a" * 40 in rendered
    completed, cut = rendered[: rendered.index("Describe it")], rendered[rendered.index("Describe it") :]
    assert "cut off" not in completed.lower()
    assert "cut off" in cut.lower()
