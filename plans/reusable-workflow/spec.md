# Explore a reusable workflow in Studio

Approved implementation agreement. Source [Start a reusable workflow](../../docs/stories/shared-project/story.md). Branch `feature/reusable-workflow/main` from `0c7e0b53a2b60d2f398a8d18d205be4a94e0cef6`. Keep the [slice plan](plan.md) in this directory and archive it beside the source story in `docs/stories/shared-project/`.

## Trellis-only MVP

Run `make studio-demo` locally in this checkout. Use the real Studio application with an explicitly selected demo entry, clearly marked synthetic images, scripted replies and fixture operations. Reuse existing test support and application boundaries. Keep normal startup unchanged. Never reach external services, installed engines, credentials or user projects. Keep example state across reloads within the demo session. Reset restores the initial examples without affecting other data.

The operator can try any available action in any sensible order, including changing their mind. Provide useful visual comparisons, editable inputs, stateful results and links. No fixed walkthrough, modal guide or hardcoded sequence of clicks. All engine behavior below is simulated for this delivery. The independent reviewer verifies the four journeys in Chromium.

## What the operator must be able to do

1. **Find my project.** Open a named project from the configured directory or start a new one with a unique, editable title. Open on empty Main. Return to an existing project and recover the selected result and conversation. Keep passive external browsing available. Starting from an external workflow requires a separately chosen destination and leaves the source intact.
2. **Describe what I want.** Ask for composition, palette and texture from three independent images, followed by adjustable film grain. See the actual workflow, three named input roles, control and expected output before attaching images. Prepare the same editable draft from a supplied workflow. Direct controls remain available when the agent cannot reply. The agent can clarify and request preparation. Only the operator approves execution.
3. **See what is missing.** Show missing capabilities and available alternatives separately from unfilled image slots. A missing model must never cause automatic substitution or submission. Bind the three images by role and set grain. Review the resulting workflow, inputs, seed settings, output count and budget. A ready selection offers its next action immediately. No workflow preparation, selection or editing submits a render.
4. **Run once without scoring.** Explicit approval of that exact candidate authorizes one standalone execution, one replica and one output in this proof. No search, analyst or lesson is needed. Resolve a seed of zero at the actual reported locations. A repeated request recovers the operation. Changes need new approval. Reconnecting during uncertainty never resubmits work.
5. **Inspect my result.** Lead with the image, change and outcome. Show its actual starting point, inputs, settings and available evidence on demand. Keep a failed execution visible even with no image. Distinguish unavailable media, assessment failure, absent assessment and measured zero. A score or check never decides whether the operator can select a usable result. The first execution leaves Main empty.
6. **Keep the result I chose.** Try a second version with different sampler settings, seed and reference bytes under the same filename. Explicitly accept the earlier successful result through Optimus. A changed basis needs renewed review. Reopening or repeating acceptance recovers exactly one revision and both iteration cards. Preserve the chosen conversation, proposal, bindings, workflow, execution and artifact identities.
7. **Direct a change.** [Change Main](../../docs/stories/directed-main/story.md) by previewing a red tint. Apply and run publishes on success. Distinguish replacing Texture from removing its input. A failed execution or stale base keeps evidence without overwriting Main.
8. **Regenerate and assess.** [Run again](../../docs/stories/regenerate/story.md) with the same settings. Each intentional execution produces its own card. Preserve literal zero. Show a random draw separately from its effective seed. Preserve identities for distinct outputs. Request additional assessments on a selected result without rendering or moving Main. Keep earlier measurements, unjudged results, zero and assessment errors distinct.
9. **Explore and integrate.** [Branch from history](../../docs/stories/explore-integrate/story.md) after removing Texture on Main 3. Fork three-input Main 2 idle, then approve bounded exploration. Inspect an earlier result while later ones arrive. Use its glass effect as evidence in a fresh adaptation on current two-input Main. Approve the session, inspect candidates and accept one explicitly or decline. Keep the tint and both source links. Preserve historical Texture only where it was present.

## Later installed integration

Validate the accepted target with the installed Optimus CLI at the same project root after temporary execution storage is gone. Independently inspect the retained manifest and match the image digest from the shell. Verify original inputs and no extra renders or search history. These checks are outside demo acceptance.

## Boundaries

Studio presents provider records, saves user authorization and associates navigation, drafts and conversations with them. When integrated, use the Optimus CLI for all project and workflow operations. Optimus alone writes durable iteration history and Main. comfy-opt supplies workflow expertise, resolved input and output evidence through Optimus. No private writer, graph editor, heuristic seed discovery or secondary history in Studio.
