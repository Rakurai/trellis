import { adaptedEntry, TOTAL } from "./adapt";
import { exampleDraft, fingerprint } from "./draft";
import { effectsOf } from "./adapt";
import { recordOf, resultPicture, type StoredAttempt } from "./results";

/*
 * What adapting a finding onto Main rests on, below the operator's view: each candidate lays only the chosen effect over Main's own
 * picture at its own strength, and Main's next revision, made from the draft that carries the same effect, draws the same picture.
 */

const draft = { ...exampleDraft(), choices: { Composition: "composition-harbor", Palette: "palette-dusk" }, roles: ["Composition", "Palette"], tint: true };
const stored: StoredAttempt = { id: "main-3", draft, fingerprint: fingerprint(draft), position: 0 };
const main = { revision: 3, name: "Main revision 3", picture: resultPicture(stored) as string, record: recordOf(stored, 3) };

test("glass alone makes a candidate of its own on Main's picture, with Main's inputs and settings and no rain", () => {
  const entries = Array.from({ length: TOTAL }, (_, index) => adaptedEntry("adapt-a", 1, index, ["glass"], main, "Rain and glass together"));
  expect(new Set(entries.map((each) => each.picture)).size).toBe(TOTAL);
  for (const each of entries) {
    expect(each.picture).not.toBe(main.picture);
    expect(each.effects.rain).toBeUndefined();
    expect(each.applied.join(" ")).not.toMatch(/rain/i);
    expect(each.record.inputs).toEqual(main.record.inputs);
    expect(each.record.settings).toEqual(main.record.settings);
    expect(each.record.parent).toMatchObject({ kind: "iteration", id: main.record.id });
  }
});

test("a draft that carries a candidate's effects draws the candidate's picture, and a new session has candidates of its own", () => {
  const [first] = [adaptedEntry("adapt-a", 1, 0, ["glass"], main, "x")];
  const next = { ...draft, adapted: first?.effects };
  expect(resultPicture({ ...stored, draft: next })).toBe(first?.picture);
  expect(fingerprint(next)).not.toBe(fingerprint(draft));
  expect(adaptedEntry("adapt-a", 2, 0, ["glass"], main, "x").id).not.toBe(first?.id);
});

test("rain alone varies in strength, and rain with glass keeps one shower under each glass", () => {
  expect(new Set([0, 1, 2].map((index) => effectsOf(["rain"], index).rain)).size).toBe(3);
  expect([0, 1, 2].map((index) => effectsOf(["glass", "rain"], index).rain)).toEqual([2, 2, 2]);
});
