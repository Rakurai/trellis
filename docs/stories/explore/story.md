# Explore from a card

The operator leaves Main to let Optimus try several changes toward a goal, keeping every try.

## Behavior

- **Explore from here** on a card creates a branch from it (name proposed, editable), selects it and starts its conversation, which shares the parent's up to that card.
- Experiments never run on Main: the agent refuses an experiment card there and says to branch first.
- The agent writes an experiment card: a goal and, optionally, an idea in words for the first try. Submit runs the experiment; each try lands as a card and the open card counts the new ones.
- An abandoned try is a card with its reason and stage in words.
- Stop interrupts the run. Cards already committed stay.
- When the run ends a note below the cards shows Optimus's stop reason, for example that the goal was reached or that it stopped after its tries. If it made no card, the open card says that a changed goal, or changed limits in `clo/policy.yaml`, starts a new one.
- The card branched from is the starting point and keeps showing its own older goal.
- A branch other than Main can be deleted, unless it is running; its conversation stays hidden while a child branch still reads it.

## Acceptance

- Explore on Main's card, submit, and see tries as cards including an abandoned one with its reason.
- Stop during a run leaves the committed cards and an interrupted state.
- Deleting the branch while it runs is refused.
