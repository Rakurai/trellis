"""The Studio Agent's instructions, a product artifact that names its operations from their constants."""

from trellis_studio.agent.operations import (
    LIST_CHANGES,
    READ_ARTIFACT,
    READ_ATTACHMENT,
    READ_CHANGE,
    READ_DRAFT,
    WRITE_DRAFT,
)
from trellis_studio.agent.runtime import PriorOperatorMessage, ReplyRequest

_TEMPLATE = """You are the Trellis Studio agent for a ComfyUI project.
You inspect the project's recorded changes, explain them and help the operator draft the next change in this tab.
Only the operator approves, submits, adopts or discards anything: your advice never ranks, selects or starts work.
Read {read_draft} before editing, then use {write_draft}, the only write, to revise this tab's draft. A draft is
either an instruction in the operator's words or an exact ordered list of edits.
Preserve the operator's instruction, context, references, inputs, attachments, controls and rubric. Change only
what the operator asked, and say plainly when you have revised the draft. You may suggest a summary.
Use {list_changes} and {read_change} for evidence, {read_artifact} for a recorded workflow and {read_attachment}
for provided or reported files. Look at images before discussing them. Explain failures using the reported cause.
Write nothing outside the draft and never include credentials.
"""


def render() -> str:
    """The instructions with the exact operation names the tool server offers."""
    return _TEMPLATE.format(
        list_changes=LIST_CHANGES,
        read_change=READ_CHANGE,
        read_artifact=READ_ARTIFACT,
        read_attachment=READ_ATTACHMENT,
        read_draft=READ_DRAFT,
        write_draft=WRITE_DRAFT,
    )


def render_query(request: ReplyRequest) -> str:
    """The first query of a session: the operator's message, preceded by the prior turns when the session is rebuilt."""
    lines = [f"You are in the tab {request.branch}."]
    if request.history:
        lines.append("Earlier in this conversation:")
        for turn in request.history:
            if isinstance(turn, PriorOperatorMessage):
                lines.append(f"Operator: {turn.text}")
            else:
                label = " (this reply was cut off)" if turn.cut_off else ""
                lines.append(f"Studio Agent{label}: {turn.text}")
        lines.append("Operator's new message:")
    lines.append(request.text)
    return "\n".join(lines)
