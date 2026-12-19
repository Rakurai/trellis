# Integrate a card into Main

The operator brings an idea proven on a branch into Main's current workflow.

## Behavior

- **Integrate into Main** on a card of a branch other than Main creates an `integrate-…` branch at Main's tip, shares Main's conversation and sends "Integrate card <sha7> into Main" to the agent.
- The agent combines the source's goal with Main's and writes one experiment card. Submit adds what the source card's branch changed in `workflow.json` since it left Main to the instruction.
- A bar above the branch's cards names the source card. **Approve** appears once the branch has a card with images and no run is active.
- Approve squashes the branch into Main as one card and deletes the branch and its conversation.
- If Main moved, Optimus refuses and the bar shows why, with **Start again**, which deletes the branch and integrates the same card from the new tip.
- If the combined goal is not met, the operator explores further on the same branch.

## Acceptance

- Integrating a card whose branch is behind Main yields a card on a branch from Main's tip, and Approve puts one squash commit on Main.
- Main is unchanged until Approve.
- A refused Approve leaves the branch and its card intact.
