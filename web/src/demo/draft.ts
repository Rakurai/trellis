import type { components } from "../api/schema";

/**
 * The draft the demo prepares on Main: the workflow's steps, the images each input role has, grain and the seed. It is the demo's
 * own fixture, kept per project in the session. Nothing here reads a workflow beyond each step's title and type, and nothing
 * looks for a seed: where the example's seed is applied is fixture data.
 */

type RunConfig = components["schemas"]["RunConfig"];

export const EXAMPLE_DESCRIPTION =
  "Use the Composition of one image, the Palette of another and the Texture of a third, then add film grain I can adjust.";

/** The steps the demo knows. A step outside this list is a missing resource: the demo reports it and never replaces it. */
const CATALOG = ["LoadImage", "FilmGrain", "SaveImage", "ImageBlend", "ImageScale", "KSampler", "CLIPTextEncode", "VAEDecode", "EmptyLatentImage"];

/** What the demo offers in place of a step it lacks. Anything not listed here is offered the steps that adjust an image. */
const ALTERNATIVES: Record<string, string[]> = {
  ColorMatchPlus: ["ImageBlend", "FilmGrain"],
};
const ADJUSTING = ["FilmGrain", "ImageBlend", "ImageScale"];

export const DEFAULT_GRAIN = "0.25";
export const DEFAULT_SEED = "1234";

/** The samplers the demo offers, by the value a record keeps and the name an operator reads. */
export const SAMPLERS = [
  { value: "euler", label: "Euler" },
  { value: "dpmpp_2m", label: "DPM++ 2M" },
  { value: "uni_pc", label: "UniPC" },
] as const;
export const DEFAULT_SAMPLER: string = SAMPLERS[0].value;
export const samplerLabel = (value: string) => SAMPLERS.find((each) => each.value === value)?.label ?? value;

export interface DraftStep {
  title: string;
  /** The step's exact type, shown on request. */
  type: string;
  known: boolean;
}

export type SeedPolicy = "fixed" | "random";

export interface Draft {
  origin: "example" | "file";
  fileName: string | null;
  steps: DraftStep[];
  /** The image inputs, by the title the workflow gives them. */
  roles: string[];
  /** The picture each role has, by picture id. A role without one has no image yet. */
  choices: Record<string, string>;
  /** Film grain as typed; null when the workflow has no film grain step. */
  grain: string | null;
  /** The seed as typed. */
  seed: string;
  seedPolicy: SeedPolicy;
  /** The sampler, by the value a record keeps. */
  sampler: string;
  /** The step that applies the seed, or null where this draft does not say. */
  seedLocation: string | null;
  /** Whether the draft shows the drawn expected output. */
  expected: boolean;
}

const step = (title: string, type: string): DraftStep => ({ title, type, known: CATALOG.includes(type) });

/** The three-input example: three image inputs that shape one result, with film grain and the saved output. */
export function exampleDraft(): Draft {
  return {
    origin: "example",
    fileName: null,
    steps: [step("Composition", "LoadImage"), step("Palette", "LoadImage"), step("Texture", "LoadImage"), step("Film grain", "FilmGrain"), step("Save image", "SaveImage")],
    roles: ["Composition", "Palette", "Texture"],
    choices: {},
    grain: DEFAULT_GRAIN,
    seed: DEFAULT_SEED,
    seedPolicy: "fixed",
    sampler: DEFAULT_SAMPLER,
    seedLocation: "Film grain",
    expected: true,
  };
}

/** The draft a supplied UI-format workflow prepares, or the words that say why it cannot. Only titles and step types are read. */
export function draftFromWorkflow(text: string, fileName: string): Draft | string {
  let nodes: unknown;
  try {
    nodes = (JSON.parse(text) as { nodes?: unknown }).nodes;
  } catch {
    return "That file is not a workflow. Choose a ComfyUI workflow saved in UI format (.json).";
  }
  if (!Array.isArray(nodes)) return "That file is not a UI-format ComfyUI workflow: it has no list of steps.";
  const steps = nodes.flatMap((node: unknown): DraftStep[] => {
    if (typeof node !== "object" || node === null || !("type" in node) || typeof node.type !== "string") return [];
    const title = "title" in node && typeof node.title === "string" && node.title.trim() !== "" ? node.title.trim() : node.type;
    return [step(title, node.type)];
  });
  const roles = [...new Set(steps.filter((each) => each.type === "LoadImage").map((each) => each.title))];
  return {
    origin: "file",
    fileName,
    steps,
    roles,
    choices: {},
    grain: steps.some((each) => each.type === "FilmGrain") ? DEFAULT_GRAIN : null,
    seed: DEFAULT_SEED,
    seedPolicy: "fixed",
    sampler: DEFAULT_SAMPLER,
    seedLocation: null,
    expected: false,
  };
}

/** What the scripted agent says to a message, and the draft it prepares. It drafts and asks; nothing it says submits work. */
export function scriptedReply(message: string): { text: string; draft: Draft | null } {
  const named = ["Composition", "Palette", "Texture"].every((role) => message.toLowerCase().includes(role.toLowerCase()));
  if (!named)
    return {
      text: "Which images should this borrow from? Tell me what to take as Composition, Palette and Texture, or use the example description.",
      draft: null,
    };
  return {
    text: "I prepared a draft: three images (Composition, Palette and Texture) that together shape one result, with an adjustable film grain. Choose an image for each and set the grain next to them. Nothing is rendered until you approve it.",
    draft: exampleDraft(),
  };
}

export const missingSteps = (draft: Draft): DraftStep[] => draft.steps.filter((each) => !each.known);

export function alternativesFor(type: string): string[] {
  return ALTERNATIVES[type] ?? ADJUSTING;
}

/** True when `text` is a number from 0 to 1, as film grain takes. */
export const grainValid = (text: string) => text.trim() !== "" && Number.isFinite(Number(text)) && Number(text) >= 0 && Number(text) <= 1;

export const seedValid = (draft: Draft) => draft.seedPolicy === "random" || /^\d+$/.test(draft.seed.trim());

/** What still stands between the draft and a review the operator can approve, in the order to do it. */
export function needs(draft: Draft): string[] {
  return [
    ...draft.roles.filter((role) => draft.choices[role] === undefined).map((role) => `Choose an image for ${role}`),
    ...missingSteps(draft).map((each) => `${each.type} is not available here`),
    ...(draft.grain !== null && !grainValid(draft.grain) ? ["Set film grain between 0 and 1"] : []),
    ...(seedValid(draft) ? [] : ["Give the seed as a whole number"]),
  ];
}

/** The review of the draft as the studio's run config card reads it. The seed stays as typed, and zero stays zero. */
export function reviewOf(draft: Draft, purposeOf: (role: string, pictureId: string) => string): RunConfig {
  return {
    format: 1,
    workflow: { path: "workflows/demo-draft.json" },
    bindings: draft.roles.flatMap((role) => {
      const picked = draft.choices[role];
      return picked === undefined ? [] : [{ slot: role, reference_id: picked, purpose: purposeOf(role, picked) }];
    }),
    intended_change: { kind: "baseline_only" },
    evaluation: { version: "demo", checks: [] },
    budget: { seeds: draft.seedPolicy === "fixed" && /^\d+$/.test(draft.seed.trim()) ? [Number(draft.seed.trim())] : [], output_count: 1 },
  };
}

/** What makes two drafts the same candidate: the images, grain, sampler and how the seed is chosen. Approving an unchanged draft is the same request. */
export function fingerprint(draft: Draft): string {
  return JSON.stringify([
    draft.origin,
    draft.fileName,
    draft.roles.map((role) => [role, draft.choices[role] ?? null]),
    draft.grain === null ? null : Number(draft.grain),
    draft.sampler,
    draft.seedPolicy === "fixed" ? draft.seed.trim() : "random",
  ]);
}

/** Whether the draft can be approved now: every image chosen and every setting valid. */
export const approvable = (draft: Draft) => needs(draft).length === 0;
