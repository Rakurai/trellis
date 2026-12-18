import type { components } from "../api/schema";
import type { Effects } from "./effects";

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
  /** A red tint over the picture: a directed change, tried first and applied with its run. */
  tint: boolean;
  /** Effects adapted from an exploration and accepted into Main: kept by every later run of this workflow. */
  adapted?: Effects;
  /** Inputs whose removal is waiting to be applied. Until it is, the input and its image stay in the draft. */
  drop: string[];
  /** Inputs already removed from Main's workflow, so a picture is drawn without what depended on them. */
  without: string[];
  /** The ready-made example project's own workflow, which has no images to choose and draws its own picture. */
  fixture?: "rain-study";
}

const step = (title: string, type: string): DraftStep => ({ title, type, known: CATALOG.includes(type) });

/** The three-input example: three image inputs that shape one result, with film grain and the saved output. */
export function exampleDraft(): Draft {
  return {
    origin: "example",
    fileName: null,
    steps: [
      step("Composition", "LoadImage"),
      step("Palette", "LoadImage"),
      step("Texture", "LoadImage"),
      step("Texture overlay", "ImageBlend"),
      step("Film grain", "FilmGrain"),
      step("Save image", "SaveImage"),
    ],
    roles: ["Composition", "Palette", "Texture"],
    choices: {},
    grain: DEFAULT_GRAIN,
    seed: DEFAULT_SEED,
    seedPolicy: "fixed",
    sampler: DEFAULT_SAMPLER,
    seedLocation: "Film grain",
    expected: true,
    tint: false,
    drop: [],
    without: [],
  };
}

/** The ready-made example project's workflow, as it stands on its Main: no images to choose, one seed and the sampler. */
export function rainDraft(): Draft {
  return {
    origin: "example",
    fileName: null,
    steps: [step("Empty latent", "EmptyLatentImage"), step("Sampler", "KSampler"), step("Save image", "SaveImage")],
    roles: [],
    choices: {},
    grain: null,
    seed: "0",
    seedPolicy: "fixed",
    sampler: DEFAULT_SAMPLER,
    seedLocation: "Sampler",
    expected: false,
    tint: false,
    drop: [],
    without: [],
    fixture: "rain-study",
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
    tint: false,
    drop: [],
    without: [],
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

const HEAVY_GRAIN = "0.6";

/**
 * What the conversation offers to say once Main has a revision: a change worth trying with what its workflow has, in the words an operator
 * might use. It leaves out what the draft already has, so a tinted draft is offered a different change and never the same one again.
 */
export function suggestionFor(draft: Draft | null): string {
  const heavier = draft !== null && draft.grain !== null && draft.grain !== HEAVY_GRAIN;
  if (draft === null || !draft.tint) return heavier ? "Add a red tint and make the film grain heavier." : "Add a red tint to the picture.";
  if (draft.roles.includes("Texture") && !draft.drop.includes("Texture")) return heavier ? "Remove the Texture and make the film grain heavier." : "Remove the Texture.";
  if (heavier) return "Make the film grain heavier.";
  return "Remove the red tint.";
}

/**
 * What the scripted agent says to a message once Main has a revision, and the draft it leaves for review. It reads the three changes the demo
 * can make (a red tint or its removal, a heavier or lighter film grain, and removing Texture) and prepares only what the message names. Nothing it says runs anything.
 */
export function directedReply(message: string, draft: Draft, revision: number): { text: string; draft: Draft | null } {
  const said = message.toLowerCase();
  const words: string[] = [];
  let next = draft;
  if (/(remove|without|drop|no)\W+(the\W+)?(red\W+)?tint/.test(said)) {
    if (draft.tint) {
      next = { ...next, tint: false };
      words.push("the red tint removed");
    }
  } else if (/\b(tint|red)\b/.test(said) && !draft.tint) {
    next = { ...next, tint: true };
    words.push("a red tint");
  }
  if (draft.grain !== null && /grain/.test(said)) {
    const grain = /heav|more|strong|increas|coarse/.test(said) ? HEAVY_GRAIN : /light|less|soft|reduc|fine/.test(said) ? "0.1" : null;
    if (grain !== null && grain !== draft.grain) {
      next = { ...next, grain };
      words.push(`film grain ${grain}`);
    }
  }
  if (/(remove|without|drop|no)\W+(the\W+)?texture/.test(said) && draft.roles.includes("Texture") && !draft.drop.includes("Texture")) {
    next = { ...next, drop: [...next.drop, "Texture"] };
    words.push("Texture removed");
  }
  if (words.length === 0)
    return {
      text: `Main is at revision ${revision}. I can set up a red tint, a heavier or lighter film grain, or removing Texture. Tell me which, or change the images and settings yourself.`,
      draft: null,
    };
  return { text: `I set up a change to Main revision ${revision} for you to review: ${words.join(", ")}. Nothing runs until you press Apply and run, and you can discard it.`, draft: next };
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
    ...draft.roles.filter((role) => !draft.drop.includes(role) && draft.choices[role] === undefined).map((role) => `Choose an image for ${role}`),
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

/** What makes two drafts the same candidate: the images, grain, sampler, how the seed is chosen and any directed change. Approving an unchanged draft is the same request. */
export function fingerprint(draft: Draft): string {
  return JSON.stringify([
    draft.origin,
    draft.fileName,
    draft.roles.map((role) => [role, draft.choices[role] ?? null]),
    draft.grain === null ? null : Number(draft.grain),
    draft.sampler,
    draft.seedPolicy === "fixed" ? draft.seed.trim() : "random",
    draft.tint,
    draft.adapted?.glass ?? null,
    draft.adapted?.rain ?? null,
    draft.drop,
    draft.without,
  ]);
}

/** Whether the draft can be approved now: every image chosen and every setting valid. */
export const approvable = (draft: Draft) => needs(draft).length === 0;

/** Whether an input has a step that exists only for it: its own, or one named for it, such as "Texture overlay" for Texture. */
const dependsOn = (role: string, step: DraftStep) => step.title === role || step.title.startsWith(`${role} `);

/** The steps that go with an input when it is removed, apart from the input itself. */
export const dependentSteps = (draft: Draft, role: string): DraftStep[] => draft.steps.filter((each) => each.title !== role && dependsOn(role, each));

/** The draft once its waiting removals are applied: those inputs, their images and what depended on them are gone. */
export function settle(draft: Draft): Draft {
  const gone = draft.drop;
  if (gone.length === 0) return draft;
  return {
    ...draft,
    roles: draft.roles.filter((role) => !gone.includes(role)),
    choices: Object.fromEntries(Object.entries(draft.choices).filter(([role]) => !gone.includes(role))),
    steps: draft.steps.filter((each) => !gone.some((role) => dependsOn(role, each))),
    without: [...draft.without, ...gone],
    drop: [],
  };
}

/** Whether the draft asks for something its basis, the version Main holds, does not have. */
export const changed = (basis: Draft, draft: Draft) => fingerprint(basis) !== fingerprint(draft);

/** What applying the draft to its basis would change, in plain words and in the order an operator thinks of it. Replacing an image and removing its input read differently. */
export function changesOf(basis: Draft, draft: Draft, nameOf: (pictureId: string) => string): string[] {
  const words: string[] = [];
  if (draft.tint && !basis.tint) words.push("Add a red tint to the picture");
  if (!draft.tint && basis.tint) words.push("Take the red tint off the picture");
  if (draft.adapted?.glass && draft.adapted.glass !== basis.adapted?.glass) words.push("Lay the adapted glass over the picture");
  if (draft.adapted?.rain && !basis.adapted?.rain) words.push("Lay the adapted rain over the picture");
  for (const role of draft.roles) {
    if (draft.drop.includes(role)) {
      const goes = dependentSteps(draft, role).map((each) => each.title);
      words.push(`Remove ${role}: its input${goes.length === 0 ? "" : ` and ${goes.join(", ")}`} leave${goes.length === 0 ? "s" : ""} the workflow`);
      continue;
    }
    const before = basis.choices[role];
    const after = draft.choices[role];
    if (after === undefined || before === after) continue;
    words.push(before === undefined ? `Choose ${nameOf(after)} for ${role}` : `Replace the ${role} image: ${nameOf(before)} becomes ${nameOf(after)}. The input stays`);
  }
  for (const role of basis.roles) if (!draft.roles.includes(role)) words.push(`${role} is no longer an input`);
  if (draft.grain !== basis.grain && draft.grain !== null) words.push(`Film grain ${basis.grain ?? "none"} becomes ${draft.grain}`);
  if (draft.sampler !== basis.sampler) words.push(`Sampler ${samplerLabel(basis.sampler)} becomes ${samplerLabel(draft.sampler)}`);
  if (draft.seedPolicy !== basis.seedPolicy) words.push(draft.seedPolicy === "random" ? "Seed: a random draw for each render replaces the fixed seed" : `Seed: use ${draft.seed.trim()} every time`);
  else if (draft.seedPolicy === "fixed" && draft.seed.trim() !== basis.seed.trim()) words.push(`Seed ${basis.seed.trim()} becomes ${draft.seed.trim()}`);
  return words;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * The operator's waiting change laid over a basis that has moved: whatever the operator changed from the basis they started from is
 * kept, and everything else is the new basis's own, so the other change is not undone by applying this one.
 */
export function rebase(was: Draft, mine: Draft, now: Draft): Draft {
  const keep = <Key extends keyof Draft>(key: Key): Draft[Key] => (same(mine[key], was[key]) ? now[key] : mine[key]);
  return {
    ...now,
    tint: keep("tint"),
    drop: keep("drop").filter((role) => now.roles.includes(role)),
    choices: Object.fromEntries(
      now.roles.flatMap((role) => {
        const picked = same(mine.choices[role], was.choices[role]) ? now.choices[role] : mine.choices[role];
        return picked === undefined ? [] : [[role, picked]];
      }),
    ),
    grain: keep("grain"),
    sampler: keep("sampler"),
    seed: keep("seed"),
    seedPolicy: keep("seedPolicy"),
  };
}

/** What someone else changing Main while a run is in progress does, so that the run's own base is no longer Main's: a different grain, or a different sampler where there is no grain. */
export function elsewhereChange(basis: Draft): { draft: Draft; words: string } {
  if (basis.grain !== null) {
    const grain = Number(basis.grain) >= 0.5 ? "0.2" : "0.6";
    return { draft: { ...basis, grain }, words: `Film grain ${basis.grain} becomes ${grain}` };
  }
  const sampler = basis.sampler === "uni_pc" ? DEFAULT_SAMPLER : "uni_pc";
  return { draft: { ...basis, sampler }, words: `Sampler ${samplerLabel(basis.sampler)} becomes ${samplerLabel(sampler)}` };
}
