# Trellis Studio — application spec

This historical design sketch accompanies the [workspace boards](mockups/README.md). The [product intent](../intent.md) governs behavior. See the [roadmap](../../plans/roadmap.html) for what has merged and what remains proposed. The [original sketch](https://github.com/Rakurai/trellis/blob/66ff32b/docs/design/studio-spec.md) records the earlier exploration.

## A project from first render to Main

Start with a goal, workflow and references. The Studio Agent can clarify the goal in a brief exchange and prepare tool inputs. The operator reviews the exact proposal, inputs, evaluation and budget before authorizing a render. The baseline runs with zero optimization iterations. A separate operator choice establishes Main revision 1.

## Branches, attempts and conversations

Open an existing Optimus project directly. Show run branches as threads, even without messages. Keep the selected iteration stable as new commits arrive. A fork starts idle at the chosen origin with the available conversation through that point. A new launch requires its own approval.

## Evaluation and integration

Compare the selected workflow with its recorded starting point or a base chosen by the operator. Show the actual edits alongside images, measures and reported reasons. A low score, failed check or unavailable image leaves the result visible. Optimus manages its search. The operator selects a finding as evidence and approves a new Optimus session on current Main. Optimus adapts the selected mechanism and iterates. The operator reviews those results against Main, then confirms one Integration iteration or declines. Preserve the source link.

## Studio workspace

Use [Round 2](mockups/README.md) for the laptop layout. Place branch navigation beside the iteration strip, gallery and conversation. Keep a selected result, its workflow diff and the message subject together. [Architecture](../architecture.md) and the [model](../model.md) define project storage, recovery and record semantics.
