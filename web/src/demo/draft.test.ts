import { draftFromWorkflow, exampleDraft, missingSteps, needs, reviewOf, scriptedReply } from "./draft";

const file = (types: string[]) => JSON.stringify({ nodes: types.map((type, id) => ({ id, type, title: type === "LoadImage" ? `Input ${id}` : undefined })), links: [] });

test("a file that is not a workflow is explained and prepares nothing", () => {
  expect(typeof draftFromWorkflow("not json", "x.json")).toBe("string");
  expect(typeof draftFromWorkflow(JSON.stringify({ links: [] }), "x.json")).toBe("string");
});

test("a step outside the catalog stays missing and is never counted as filled by choosing images", () => {
  const made = draftFromWorkflow(file(["LoadImage", "Unheard", "SaveImage"]), "x.json");
  if (typeof made === "string") throw new Error(made);
  expect(missingSteps(made).map((step) => step.type)).toEqual(["Unheard"]);
  const filled = { ...made, choices: { "Input 0": "composition-harbor" } };
  expect(needs(filled)).toEqual(["Unheard is not available here"]);
});

test("the example's seed zero stays zero in the review, and a random draw states no seed", () => {
  const draft = { ...exampleDraft(), seed: "0" };
  expect(reviewOf(draft, () => "").budget.seeds).toEqual([0]);
  expect(reviewOf({ ...draft, seedPolicy: "random" }, () => "").budget.seeds).toEqual([]);
});

test("a message that does not name the three images is answered with a question and no draft", () => {
  expect(scriptedReply("a quiet harbor").draft).toBeNull();
  expect(scriptedReply("take the composition, palette and texture from my images").draft).not.toBeNull();
});
