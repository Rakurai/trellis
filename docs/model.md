# Domain model

These are the meanings of what Trellis shows. Optimus's commit format and comfy-opt's records own their representation.

## Card

A **card** is a commit Optimus made on a branch, one change or one try of an experiment. It carries the title, its hypothesis, result and lesson, metrics, the workflow diff, the goal it was judged on and its output images with scores and checks. Its **outcome** is one of three:

- `measured`: rendered and scored.
- `unscored`: rendered, but scoring failed or was not configured. The card says so and shows any scoring error; it is not a zero.
- `abandoned`: the try failed or was given up. The card shows Optimus's reason and the stage in words, unknown reasons as recorded.

Images are read from the output directory the commit names and checked against their recorded digest. A missing or altered file leaves the card with its other evidence and a reason. Trellis judges nothing: eligibility, scores, checks and detections are shown as recorded.

## Branch and conversation

A **branch** is a Git branch with a conversation. The conversation is keyed by an id Trellis makes, so renaming or recreating a branch name never reads another's. A branch made from a card shares its parent's conversation up to that card: the child reads the parent's first *count* entries, those before the first message sent after the card's commit time, then its own. Nothing is copied. Deleting a branch removes its conversation unless a child still reads it; then the conversation stays hidden until the last child is gone.

## Open card

The **open card** is what the Studio Agent prepared for the branch's next run. It has:

- a **kind**: `change` has an instruction for the builder in the operator's words, always non-empty; `experiment` explores toward the goal and its `change` is an idea in words or empty. An experiment's first try follows that idea, or renders the workflow unchanged, so the card branched from is the starting point.
- a **goal**, or none to keep the branch's current goal: scored axes with a name, what a high score means and a weight above zero, plus required, optional and forbidden elements. Names are unique. The operator reads it as sentences; Submit writes it as `goal.yaml`.
- **files**: attachments to place at `workflow.json` or `input/<file>`.

Its **state** is derived: `draft` until Submit; `running` while its run is alive; `failed` when the run ended without new cards or with an error, which is shown in Optimus's words. A run that produced cards removes the open card; the cards are the result. Stopping keeps the cards already committed. A finished experiment with no new commit says so and that a changed goal, or changed limits in `clo/policy.yaml`, starts a new one.

## Integration

An **integration** brings one card into Main. Its branch starts at Main's tip, whatever the source card's own branch, and records the source `{sha, title}`. It shares Main's conversation. It holds one experiment card: the agent combines the source's goal with the branch's and writes the idea, and Submit adds what the source card's branch changed in `workflow.json` since it left Main (the first 40 KB; a cut is noted) to the instruction. The difference travels in the instruction and not as a file, so nothing is committed into Main by the run.

**Approve** is offered when the branch has a card with images and no run is active. It squashes the branch into Main with `clo integrate`, titled "Integrate: <card title>", and deletes the branch and its conversation. If Main moved since the branch was made, Optimus refuses with `TARGET_MOVED`; **Start again** deletes the branch and integrates the same card from the new tip. If the combined goal is not met, the operator explores further on the same branch.
