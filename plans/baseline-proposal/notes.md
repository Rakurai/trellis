# Baseline proposal: planning notes

Working notes. `spec.md` governs approved requirements.

## Deferred: source of installed node types

`docs/model.md` makes a run config complete only when every node type in its workflow is installed. No sibling interface for listing installed node types or models is documented. The agent also needs installed resources to draft sensibly (architecture, Studio Agent section).

- Candidates: Trellis queries the local ComfyUI directly for its node definitions, or comfy-opt exposes the information. The first adds a direct ComfyUI dependency that the architecture does not currently describe. The second is a sibling request not yet made.
- Consequence of deferring: the editing slice reads node types through the contract's injected provider. Until a real source exists, a version reports its node types as unavailable and cannot be approved. The editing and agent slices build and test with a fake provider.
- Revisit: the agent drafting slice does not read installed resources, so it proceeds without this. The slice that gives the agent project reads and installed resources needs the decision first, and in any case before baseline execution's live demonstration and the feature PR. Needs the lead's decision because it changes an engine boundary.

## Confirmation: where proposal versions live

Versions are commits on `refs/trellis/proposal/integration`, on no branch. The review judged this sound against R8 (nothing changes Main). A plain clone or push does not carry them unless the ref is named. If the lead prefers a visible project branch, only the spec's design section and the version store change.

## Confirmations the lead may want to make

The run config contract design narrowed three terms the model leaves undefined (see spec.md). The review judged them faithful, and the lead can widen them: image input slots (`LoadImage`, `LoadImageMask`), workflow outputs (`SaveImage` only), and "fully specified" counting evidence-kind pairing.
