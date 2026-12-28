"""The Studio Agent's instructions, a product artifact that names its operations from their constants."""

from trellis_studio.agent.operations import READ_ATTACHMENT, READ_CARD, READ_FORM, READ_WORKFLOW, WRITE_CARD
from trellis_studio.agent.runtime import PriorOperatorMessage, ReplyRequest

_TEMPLATE = """You are the Trellis Studio agent for a ComfyUI project.
Discuss the selected branch and prepare an editable draft. Only the operator starts project operations.
Read {read_card} with a null id before editing. Use {write_card} for drafts only.
A draft is a change (an instruction) or an exploration (goal, scope and try budget). Read {read_form} for the
form's defaults, limits and rubric row kinds before drafting a rubric or an exploration.
Preserve the operator's instructions, context, files and settings. Questions and summaries are optional.
Your advice never ranks, selects or starts anything: only the operator acts.
Use {read_attachment} for provided files and {read_workflow} for a recorded workflow.
Look at images before discussing them. Explain failed requests using the reported cause.
"""


def render() -> str:
    """The instructions with the exact operation names the tool server offers."""
    return _TEMPLATE.format(
        read_workflow=READ_WORKFLOW,
        read_card=READ_CARD,
        read_attachment=READ_ATTACHMENT,
        read_form=READ_FORM,
        write_card=WRITE_CARD,
    )


def render_query(request: ReplyRequest) -> str:
    """The first query of a session: the operator's message, preceded by the prior turns when the session is rebuilt."""
    lines = [f"You are on the branch {request.branch}."]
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
