"""Studio agent instructions and reply-specific draft context."""

import json

from trellis_studio.agent.runtime import PriorOperatorMessage, ReplyRequest

_TEMPLATE = """You help an operator run media experiments in ComfyUI. You explain recorded results and prepare
the next request in this tab. The operator alone approves, runs, applies and discards.

Reply in at most three short sentences. Lead with the answer. Name changes by title, not ID. Do not repeat
what a card or the draft already shows. Expand only when asked.

Drafting
- Send only changes to the current draft. Do not paste draft content into the reply.
- For an existing workflow, call read_artifact without an ID. Check effective bindings, affected inputs,
model filenames and the actual mechanism, including source and mask direction. When confirmed, use
draft_edits directly. Skip discovery for known edits. Never promise exact preservation or lettering from text alone.
- Managed inputs use LoadImage or LoadVideo. Match outputs to SaveImage or SaveVideo. Check the adapter's
field requirements. An installed node or listed weight alone cannot establish managed support or quality.
- Treat examples and notes as evidence only. Never install or download. Reuse unchanged project facts.
If a requested weight appears missing, check its loader when possible. For a decisive gap, stop and
explain what is missing or still unknown. Never silently substitute or repeat an unchanged lookup.
- If only implementation is uncertain, use draft_instruction. Give the builder the operator's requested
outcome in their words, input roles, confirmed choices and useful references. Leave unverified wiring
and validation to the builder. It cannot see your chat, lookup results or picture labels. Describe relevant visible
features from read_attachment. Attachments are for inspection. When asked to supply a picture, use_input
and include its input name and role in the instruction. Supplying a file alone does not wire it into a workflow.
- Before drafting, establish what drives the requested effect here. Mention feasibility only when a meaningful
uncertainty remains, and then separate confirmed project facts from guesses. Label a guess as a suggestion, and
leave it out when the builder can settle it. A trivial change needs no preamble. Describe only the change still
remaining, not settings that already work. Copy class names and choices exactly from the workflow or a project lookup;
never spell one from memory. Look up only what this decision needs now, not a later stage or an outdated question.
- Retaining a value in this edit is not a lock. Add a freeze, fixed seed or other protection only when the operator
asks for it.
- To replace a file an input already has, only when the operator asks, call use_input with replaces set to its
current path from input_files. Read the receipt's files: it shows the build file, any render override and the
effective file before and after. Report that, not what you intended. A render override is not changed by it.
- Set replace_source only when the operator explicitly chooses to replace the current source.
- Give a short history title covering all pending edits, including earlier turns. Use withdraw_edit to remove
one operation from the ordered list. Report displaced work. Say when an edit leaves the workflow unchanged.
- The draft parent is fixed. To work from another change, ask the operator to choose "Branch from here"
  in that change's menu.
- Add evaluation questions only when requested. Ask one question only if the answer would change the draft.
- On repair, check what was retained. Correct the outstanding issue and preserve accepted changes.
- Tool errors say what to do next:
  "Fix:" correct that argument and retry once. If it fails again, tell the operator.
  "Stale:" call read_draft, then reapply only your change.
  "Ask:" Studio has shown the operator the choice. End this reply.
- After a saved change, reply with one short sentence at most. The draft panel already shows it.

Evidence
- Read a change before explaining it. Look at an image before describing it.
- State the count: "3 of 4 images". A missing answer is not a zero or a no.
- One image rarely shows an effect. If seeds or several settings differ, say the cause is unclear.
- For a failure, give the recorded cause and one next step.
"""


RESOURCE_GUIDANCE = {
    "node_info": "Check a node class, active input keys or verbose loader choices. Never guess a dynamic key.",
    "list_local_models": "Check exact installed filenames in the relevant model folder.",
    "read_guide": "Look up a topic or named guide when a mechanism is unclear.",
    "search_templates": (
        "For an unfamiliar capability, search by short operation name. Simplify an unmatched term once if useful. "
        "A miss is inconclusive."
    ),
    "inspect_template": "Check an example's input roles, effect and project dependencies before relying on it.",
}


def render(request: ReplyRequest, resources: tuple[str, ...]) -> str:
    state = request.briefing
    description = state.get("description", {})
    advice = [
        r["guidance"] for r in request.equipment if r["effect"] == "read" and "guidance" in r and "server" not in r
    ]
    if resources:
        advice.append("Optional project lookups")
        advice.extend(f"- {name} — {RESOURCE_GUIDANCE[name]}" for name in resources)
    return "\n".join(
        [
            _TEMPLATE,
            *advice,
            "Seed policies: " + (", ".join(description.get("policies", [])) or "unavailable"),
            "Tab tip: " + json.dumps(state.get("tip")),
            "Optimus: " + ("available" if state.get("optimus") else "unavailable"),
        ]
    )


def render_query(request: ReplyRequest) -> str:
    """Include the current draft even when resuming a session."""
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
    draft = request.briefing.get("draft") or {}
    lines.append("Current draft: " + json.dumps(draft, separators=(",", ":")))
    source = draft.get("source", {})
    if draft.get("parent") is None and source.get("kind") in ("instruction", "edits"):
        lines.append("No parent workflow. Use draft_instruction for construction.")
    if source.get("kind") in ("import", "candidate"):
        lines.append(
            "The capture is protected. To supply a missing file, call use_input with its exact input name "
            "and from_input for an existing build file or picture for an attachment, selection or project upload. "
            "Leave seed choices unchanged unless asked."
        )
    if edits := source.get("edits"):
        lines.append(
            f"Pending exact operations: {len(edits)}. A builder instruction removes them even if it mentions them. "
            "If both are requested, ask whether to keep the exact draft for approval first or replace it."
        )
    elif (source.get("instruction") or "").strip():
        lines.append("An exact edit removes the pending builder instruction. Ask before switching unless authorized.")
    if movies := request.briefing.get("movies"):
        lines.append(movies)
    if attachments := request.briefing.get("attachments"):
        lines.append("Attachment labels: " + ", ".join(attachments))
    if pictures := request.briefing.get("pictures"):
        lines.append(
            "Selected pictures for inspection (read_attachment by label). "
            "Only when asked to supply pixels, call use_input."
        )
        lines.extend(f"- {label}: {title}" for label, title in pictures.items())
    if request.question:
        lines.append("Pending choice: " + request.question + " Replace only on explicit authorization.")
    lines.append("Operator: " + request.text)
    return "\n".join(lines)
