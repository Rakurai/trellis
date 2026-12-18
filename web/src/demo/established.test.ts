import { DemoSession } from "./session";
import { changesOf, dependentSteps, directedReply, exampleDraft, fingerprint, rebase, settle, suggestionFor } from "./draft";
import { tinted, illustrate } from "./pictures";

/*
 * What the established-Main journeys rest on, below the operator's view: the red tint is one more layer on a drawing, a removal takes
 * the input and what depends on it while a replacement keeps the input, a change laid over a Main that has moved keeps both, and a
 * stored session is read only in the current shape.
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

test("a change laid over a Main that has moved keeps the operator's change and the other one", () => {
  const mine = { ...chosen, tint: true };
  const now = { ...chosen, grain: "0.6" };
  const laid = rebase(chosen, mine, now);
  expect(laid.tint).toBe(true);
  expect(laid.grain).toBe("0.6");
});

test("the agent on established Main prepares only the change the message names, says so, and asks when it names none", () => {
  const suggested = directedReply(suggestionFor(chosen), chosen, 2);
  expect(suggested.draft).toMatchObject({ tint: true, grain: "0.6", drop: [] });
  expect(suggested.text).toMatch(/red tint.*film grain 0\.6.*Apply and run/);
  const tinted = { ...chosen, tint: true };
  expect(suggestionFor(tinted)).toBe("Remove the Texture and make the film grain heavier.");
  const again = directedReply(suggestionFor(tinted), tinted, 2);
  expect(again.draft).toMatchObject({ tint: true, grain: "0.6", drop: ["Texture"] });
  const settled = { ...tinted, grain: "0.6", drop: ["Texture"] };
  expect(suggestionFor(settled)).toBe("Remove the red tint.");
  expect(directedReply(suggestionFor(settled), settled, 2).draft).toMatchObject({ tint: false });
  expect(directedReply("Remove the Texture please", chosen, 2).draft?.drop).toEqual(["Texture"]);
  const unclear = directedReply("Make it nicer", chosen, 2);
  expect(unclear.draft).toBeNull();
  expect(unclear.text).toMatch(/red tint/);
});

test("a stored session without the current shape is ignored for the starting examples, and the key it was kept under is left alone", async () => {
  window.sessionStorage.clear();
  const earlier = JSON.stringify({ projects: [{ name: "Old", example: false, location: "integration", entries: [], draft: null, attempts: [], accepted: null }], open: "Old" });
  window.sessionStorage.setItem("trellis-demo-session.v1", earlier);
  window.sessionStorage.setItem("trellis-demo-session.v2", earlier);
  const session = new DemoSession(window.sessionStorage);
  expect((await session.directory.list()).projects.map((project) => project.name)).toEqual(["Rain study"]);
  expect(window.sessionStorage.getItem("trellis-demo-session.v1")).toBe(earlier);
});
