# Studio workspace for MVP2

These design targets extend the [laptop boards](mockups/README.md). The [roadmap](../../plans/roadmap.html) distinguishes delivered behavior from proposals.

## Enter a project

List the projects in the configured directory with **Open** and **New project**. Give a new workspace an editable name such as “Untitled 1”. Keep host and container paths out of the ordinary creation flow. Open on Main. Show Integration when there is a finding to adapt. Avoid repeating the same empty status in navigation and content.

Lead with “What should this workflow do?” Offer workflow import and direct controls alongside the conversation. If the agent is unavailable, explain why when known and keep the draft and direct actions usable. Ask for images when the workflow has a use for them. Show why each is needed.

## Direct the next result

Keep the selected image, change summary, outcome and next action visible together. For a reusable workflow, show named input slots and controls such as grain strength. Distinguish replacing an image from removing its input. Label the seed controls by what they affect. Show how many renders the approval covers.

Give each proposal a readable description and selected state. Show missing inputs or the approval action immediately after saving. Group expandable workflow, evaluation and identity details under headings with visible open and closed states. Offer the selected workflow in ComfyUI when available. An optional measurement can be requested from the result.

| Context | Primary decision |
| --- | --- |
| Empty Main | Review a draft, approve one render, then accept the chosen baseline separately |
| Established Main | **Apply and run** or **Run again**. Preview that success advances Main |
| Exploration | Confirm the origin, editable scope, goal and budget. Follow progress without losing the selected card |
| Integration | Review source and current Main together. Approve adaptation, then accept one candidate or decline |

## Read an iteration

Use the same card in each thread. Place the result beside its starting version and show the actual differences. Keep exact identifiers and diagnostics available on demand. Render failures show what failed and what remains available. Label an unmeasured image plainly. Keep a separate place for later measurements. Show a successful render awaiting a new review after Main moved with both versions identified.

The card is one component, `IterationCard`, over a frontend `IterationRecord` (`web/src/iteration.ts`): exact identity apart from the display title, the actual parent (an iteration with its workflow version, or an empty origin), requested and applied changes as separate lists, inputs by role with exact identity and filename, settings with the requested and effective value, execution status with a failure summary, the output as retained, unavailable (identity kept) or none, and an assessment that is only ever absent in the first milestone. An absent assessment reads "Not measured" and never as a failure. The card is read-only. A result surface obtains the record through an `IterationSource` supplied to `App`, keyed by the surface's own address. The production binding reports the record unavailable until the producer's contract exists, and the surface keeps its other evidence.
