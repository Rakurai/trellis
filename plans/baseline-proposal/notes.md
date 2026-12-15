# Baseline proposal: planning notes

Working notes. `spec.md` governs approved requirements.

## Deferred: source of installed node types

`docs/model.md` makes a run config complete only when every node type in its workflow is installed. No sibling interface for listing installed node types or models is documented. The agent also needs installed resources to draft sensibly (architecture, Studio Agent section).

- Candidates: Trellis queries the local ComfyUI directly for its node definitions, or comfy-opt exposes the information. The first adds a direct ComfyUI dependency that the architecture does not currently describe. The second is a sibling request not yet made.
- Consequence of deferring: the editing slice reads node types through the contract's injected provider. Until a real source exists, a version reports its node types as unavailable and cannot be approved. The editing and agent slices build and test with a fake provider.
- Revisit: the agent drafting slice does not read installed resources, so it proceeds without this. The slice that would give the agent installed resources was cut with trusted entry, yet the story still lists installed resources among the agent's reads (behavior and criteria 8). Whether that read stays in this feature, and where node types come from, needs the lead's decision before the feature PR, and in any case before baseline execution's live demonstration. It changes an engine boundary.

## Confirmation: where proposal versions live

Versions are commits on `refs/trellis/proposal/integration`, on no branch. The review judged this sound against R8 (nothing changes Main). A plain clone or push does not carry them unless the ref is named. If the lead prefers a visible project branch, only the spec's design section and the version store change.

## Confirmation: the agent's tool argument validation

The agent's tool schemas drop the top-level `required`, so a missing field is refused by Trellis in its own words. The SDK still validates types and enums before the handler runs and returns its message to the model, which can quote a value the model supplied. No path sends that text to the thread or Trellis's logs. If the lead wants Trellis to be the only source of validation text, make the schemas permissive in type. Real SDK behavior is unverified.

## Limitations from the agent slice, for later planning

- The agent cannot read a stored workflow's text values, so it adapts a workflow the operator pastes or one it drafts. A later read of installed resources could widen the summary by giving it the node schema.
- A draft call that begins after a stop request but before the stream ends still saves. If recording the saved-draft note fails after the commit, the thread says the draft was not saved though the version exists.
- `Proposal.tsx` sets the parent's selection during render, which React may warn about. Move it into an effect when the file is next touched.

## Confirmations the lead may want to make

The run config contract design narrowed three terms the model leaves undefined (see spec.md). The review judged them faithful, and the lead can widen them: image input slots (`LoadImage`, `LoadImageMask`), workflow outputs (`SaveImage` only), and "fully specified" counting evidence-kind pairing.
