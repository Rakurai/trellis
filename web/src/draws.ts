import type { Draft, Schema } from "./studio";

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
