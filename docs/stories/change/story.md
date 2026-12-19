# Change a workflow

The operator creates a project or opens one, describes the result they want and gets a first workflow. Later they ask for a change to it and get a new card.

## Behavior

- Creating a project makes the directory and runs `clo start`. The setup commit is not a card, so Main shows "What should this workflow do?" until the first change.
- Opening checks that Main holds `clo/manifest.json`, restores the last project on start and explains a failure on the form: not a project, open in another studio, or a refused start.
- In the conversation the operator attaches pictures and optionally a ComfyUI export. The agent asks only for what is missing, then writes the open card: one instruction and, when the branch should be judged differently, a goal.
- The open card shows the instruction and goal in words and its files. Submit starts one run. While it runs the card shows "Working" with elapsed time. Submit is unavailable while any run in the project is active.
- A "change" can be to use a different seed or to render the workflow unchanged; both produce a new card.
- When the commit lands the open card becomes the commit card with its images, metrics and, when scoring failed, the scoring error.
- A failed run leaves the open card with the error in Optimus's words and Submit again.

## Acceptance

- Describing a three-image workflow and submitting produces a card on Main with images.
- Closing and reopening Trellis during a run shows it still running, then the finished card.
- A card whose images are missing still shows its metrics and the reason.
- An unset `ANTHROPIC_API_KEY` is reported in the workspace.
