# Workspace polish

**Outcome.** The workspace controls behave as the PRD says: each panel's collapse control lives in its title bar, one control sends or stops, and an unscored card always explains itself.

**Source.** `plans/roadmap.html` item "Workspace polish"; PRD W1, W2, K2.

## Behavior

- W1: each panel's collapse chevron sits in that panel's title bar, not over its content.
- W2: while the agent replies or an operation runs in the conversation's branch, Send becomes Stop and interrupts the reply or the operation. There is no second button. When nothing runs it is Send again. The draft form stays read-only while a reply runs (already delivered).
- K2: an unscored card shows its reason on the card itself, not only in Details, and never a zero. With an empty rubric a card shows outputs and any lesson and nothing resembling a score, rank or verdict.

## Acceptance criteria

1. In every panel the collapse control is in the title bar; none floats over content.
2. During a reply the only send-area control is Stop, and it stops the reply; the separate "Stop reply" button is gone.
3. While an operation the branch is running (change, explore, integrate) is in progress, Stop interrupts it using the stop path the app already has for operations; if none exists for an operation kind, that kind is reported to the lead rather than invented.
4. When nothing runs the control reads Send and is disabled on an empty draft.
5. An unscored card shows Optimus's recorded reason on the card, without opening Details.
6. A test covers an empty rubric: no score, rank or verdict appears.

## Out of scope

Anything needing Optimus or comfy-opt changes, live cards and run following, explorations, integration.
