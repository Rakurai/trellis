# Baseline proposal: planning notes

Working notes. `spec.md` governs approved requirements.

## Deferred: source of installed node types

`docs/model.md` makes a run config complete only when every node type in its workflow is installed. No sibling interface for listing installed node types or models is documented. The agent also needs installed resources to draft sensibly (architecture, Studio Agent section).

- Candidates: Trellis queries the local ComfyUI directly for its node definitions, or comfy-opt exposes the information. The first adds a direct ComfyUI dependency that the architecture does not currently describe. The second is a sibling request not yet made.
- Consequence of deferring: the editing slice reads node types through the contract's injected provider. Until a real source exists, a version reports its node types as unavailable and cannot be approved. The editing and agent slices build and test with a fake provider.
- Revisit: before the agent slice reads installed resources, and in any case before baseline execution's live demonstration and the feature PR. Needs the lead's decision because it changes an engine boundary.

## Confirmations the lead may want to make

The run config contract design narrowed three terms the model leaves undefined (see spec.md). The review judged them faithful, and the lead can widen them: image input slots (`LoadImage`, `LoadImageMask`), workflow outputs (`SaveImage` only), and "fully specified" counting evidence-kind pairing.
