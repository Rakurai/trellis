import { sourceKey, type Picture } from "./pictureData";

export const SELECTION_LIMIT = 4;
export const PREVIEW_DELAY_MS = 300;

export type Size = { width: number; height: number };
export type Transform = { scale: number; positionX: number; positionY: number };

/** Select one role per file. Choosing a different owner keeps this file in its existing slot. */
export function toggled(selected: Picture[], picture: Picture): { selected: Picture[]; notice: string | null } {
  const sameFile = selected.find((s) => s.path === picture.path);
  if (sameFile && sourceKey(sameFile) !== sourceKey(picture)) {
    return { selected: selected.map((p) => p === sameFile ? picture : p), notice: null };
  }
  if (sameFile) {
    return { selected: selected.filter((s) => s.path !== picture.path), notice: null };
  }
  if (selected.length >= SELECTION_LIMIT) {
    return { selected, notice: `Four files is the limit. Remove one to select ${picture.label}.` };
  }
  return { selected: [...selected, picture], notice: null };
}

export const sameSize = (a: Size | undefined, b: Size | undefined) =>
  a !== undefined && b !== undefined && a.width === b.width && a.height === b.height;

/** Zoom and pan carry over between images of equal dimensions; any other size returns to Fit. */
export const carriedTransform = (previous: Size | undefined, next: Size, transform: Transform | null): Transform | "fit" =>
  transform !== null && sameSize(previous, next) ? transform : "fit";

/** Linked panes follow one another only when every known size is the same. */
export function canLink(sizes: (Size | undefined)[]) {
  return sizes.length > 1 && sizes.every((s) => s !== undefined && sameSize(s, sizes[0]));
}

/** Input paths whose values are not identical across the pictures, with each picture's value (undefined where unrecorded). */
export function inputDifferences(pictures: Picture[]): { key: string; values: (string | undefined)[] }[] {
  const keys = [...new Set(pictures.flatMap((p) => Object.keys(p.inputs ?? {})))].sort();
  return keys
    .map((key) => ({ key, values: pictures.map((p) => p.inputs?.[key]) }))
    .filter(({ values }) => values.some((v) => v !== values[0]));
}

/** What is known about where a file came from, in reading order. */
export const provenance = (p: Picture) =>
  [p.change && `version ${p.change}`, p.workspace && `workspace ${p.workspace}`, p.run && `run ${p.run}`, p.sample && `sample ${p.sample}`, p.seed && `seed ${p.seed}`]
    .filter((part): part is string => Boolean(part));

export const baseName = (path: string) => path.split("/").pop() ?? path;
