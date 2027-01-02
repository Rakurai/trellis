import type { Change, Draft, Schema, StudioState } from "./studio";

/** An empty list is authoritative for a known graph. An instruction can still introduce seeds. */
export function fixedRandomness(controls: Schema["Controls"] | undefined, known = false) {
  const rows = controls?.randomness;
  const frozen = controls?.frozen;
  return !!rows && (known || rows.length > 0) &&
    rows.every(row => row.policy === "fixed" || (Array.isArray(frozen) && frozen.includes(row.path)));
}

export function singleDraw(draft: Draft) {
  return fixedRandomness(draft.controls, !!draft.lock || ["candidate", "edits"].includes(draft.source.kind));
}

/** Rendering needs a running project instance. Offline inspection and scoring of retained samples do not. */
export function renderBlock(state: StudioState) {
  if (state.comfyui?.status === "starting") return "ComfyUI is starting…";
  if (state.comfyui?.status === "stopped") return "Start ComfyUI to render.";
  return null;
}

export function singleRender(change: Change) {
  return change.adapter.name === "comfy-opt" &&
    (change.effective_controls?.randomness == null || fixedRandomness(change.effective_controls, true));
}
