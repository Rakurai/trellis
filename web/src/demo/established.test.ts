import { DemoSession } from "./session";
import { changesOf, dependentSteps, exampleDraft, fingerprint, rebase, settle } from "./draft";
import { tinted, illustrate } from "./pictures";

/*
 * What the established-Main journeys rest on, below the operator's view: the red tint is one more layer on a drawing, a removal takes
 * the input and what depends on it while a replacement keeps the input, a change laid over a Main that has moved keeps both, and a
 * session stored before directed changes existed still opens on the Main it had.
 */

const decode = (src: string) => decodeURIComponent(src.slice(src.indexOf(",") + 1));
const chosen = { ...exampleDraft(), choices: { Composition: "composition-harbor", Palette: "palette-dusk", Texture: "texture-canvas" } };
const nameOf = (id: string) => id;

test("a red tint adds one red layer to a demo drawing, leaves it well-formed and synthetic, and leaves any other address alone", () => {
  const plain = illustrate({ composition: "composition-harbor", palette: "palette-dusk", texture: "texture-canvas", grain: 0.25 });
  const red = tinted(plain);
  expect(red).not.toBe(plain);
  const document = new DOMParser().parseFromString(decode(red), "image/svg+xml");
  expect(document.querySelector("parsererror")).toBeNull();
  expect(decode(red)).toContain("SYNTHETIC");
  expect(decode(red).split("#e0262e")).toHaveLength(2);
  expect(tinted("https://example.test/picture.png")).toBe("https://example.test/picture.png");
});

test("removing Texture takes its input and its overlay out, where replacing its image keeps the input, and the two read differently", () => {
  const replaced = { ...chosen, choices: { ...chosen.choices, Texture: "texture-rough-paper" } };
  const removing = { ...chosen, drop: ["Texture"] };
  expect(changesOf(chosen, replaced, nameOf)).toEqual(["Replace the Texture image: texture-canvas becomes texture-rough-paper. The input stays"]);
  expect(changesOf(chosen, removing, nameOf)).toEqual(["Remove Texture: its input and Texture overlay leave the workflow"]);
  expect(dependentSteps(chosen, "Texture").map((step) => step.title)).toEqual(["Texture overlay"]);

  const removed = settle(removing);
  expect(removed.roles).toEqual(["Composition", "Palette"]);
  expect(removed.choices).not.toHaveProperty("Texture");
  expect(removed.steps.map((step) => step.title)).toEqual(["Composition", "Palette", "Film grain", "Save image"]);
  expect(fingerprint(removed)).not.toBe(fingerprint(chosen));
});

test("a change laid over a Main that has moved keeps the operator's change and the other one, and a draft with no directed change keeps its fingerprint", () => {
  const mine = { ...chosen, tint: true };
  const now = { ...chosen, grain: "0.6" };
  const laid = rebase(chosen, mine, now);
  expect(laid.tint).toBe(true);
  expect(laid.grain).toBe("0.6");
  expect(fingerprint(chosen)).toBe('["example",null,[["Composition","composition-harbor"],["Palette","palette-dusk"],["Texture","texture-canvas"]],0.25,"euler","1234"]');
});

test("a session stored before directed changes existed opens on its Main revision 1 and the result it came from", () => {
  window.sessionStorage.clear();
  const draft = chosen;
  const attempt = { id: "demo-old-1", draft, fingerprint: fingerprint(draft), position: 0 };
  window.sessionStorage.setItem(
    "trellis-demo-session.v1",
    JSON.stringify({ projects: [{ name: "Old", example: false, location: "integration", entries: [], draft: null, attempts: [attempt], accepted: attempt.id }], open: "Old" }),
  );
  const session = new DemoSession(window.sessionStorage);
  const now = session.mainNow();
  expect(now?.revision).toBe(1);
  expect(now?.source.id).toBe(attempt.id);
  expect(session.draft()).toEqual(draft);
  expect(session.results().map((result) => result.revision)).toEqual([1]);
});
