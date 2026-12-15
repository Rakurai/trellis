# Baseline proposal: planning notes

Working notes. `spec.md` governs approved requirements.

## Settled: source of installed node types

`docs/model.md` makes a run config complete only when every node type in its workflow is installed. This feature reads node types through the contract's injected provider, and the real studio composes none, so a version reports its node types as unavailable and no version shows ready until a source is wired.

The lead settled this: baseline execution already has a production source, `ComfyUIInspector`, which queries ComfyUI's `/object_info`, and the execution agent wires it into proposal readiness when it syncs from `main`. The agent's own installed-resources read belongs to the trusted-entry feature, and the story no longer lists it here. The agent's workflow summary withholds text values, and the trusted-entry feature owns scrubbing it later.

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
