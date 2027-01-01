import { expect, it } from "vitest";
import type { Picture } from "./pictureData";
import { canLink, carriedTransform, inputDifferences, toggled } from "./viewer";

const pic = (n: number, extra: Pick<Picture, "inputs"> = {}): Picture => ({ kind: "preview", workspace: "w", path: `out/${n}.png`, label: `Image ${n}`, ...extra });
const t = { scale: 2, positionX: -10, positionY: 5 };

it("refuses a fifth selection without replacing or reordering the four chosen", () => {
  const four = [1, 2, 3, 4].map((n) => pic(n));
  const refused = toggled(four, pic(5));
  expect(refused.selected).toBe(four);
  expect(refused.notice).toMatch(/Four files is the limit/);
  expect(toggled(four, pic(2)).selected.map((p) => p.path)).toEqual(["out/1.png", "out/3.png", "out/4.png"]);
});

it("keeps zoom and pan for equal dimensions and fits when the size changes", () => {
  expect(carriedTransform({ width: 512, height: 512 }, { width: 512, height: 512 }, t)).toEqual(t);
  expect(carriedTransform({ width: 512, height: 512 }, { width: 512, height: 768 }, t)).toBe("fit");
  expect(carriedTransform(undefined, { width: 512, height: 512 }, t)).toBe("fit");
});

it("links panes only when every dimension is known and equal", () => {
  const a = { width: 8, height: 8 };
  expect(canLink([a, { ...a }])).toBe(true);
  expect(canLink([a, undefined])).toBe(false);
  expect(canLink([a, { width: 8, height: 9 }])).toBe(false);
});

it("lists only inputs that differ, treating an unrecorded value as different", () => {
  const diff = inputDifferences([
    pic(1, { inputs: { "3.cfg": "7", "3.steps": "20" } }),
    pic(2, { inputs: { "3.cfg": "8", "3.steps": "20" } }),
    pic(3, { inputs: { "3.steps": "20" } }),
  ]);
  expect(diff).toEqual([{ key: "3.cfg", values: ["7", "8", undefined] }]);
});

it("uses the selected owner when a preview also serves as a published reference", () => {
  const preview = pic(1);
  const reference: Picture = { kind: "reference", change: "B", path: preview.path, label: "Published" };
  const { selected } = toggled([preview, pic(2)], reference);
  expect(selected).toEqual([reference, pic(2)]);
  expect(toggled(selected, reference).selected).toEqual([pic(2)]);
});
