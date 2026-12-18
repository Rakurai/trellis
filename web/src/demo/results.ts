import type { components } from "../api/schema";
import type { IterationRecord, Observation } from "../iteration";
import { type Draft, samplerLabel } from "./draft";
import { withEffects } from "./effects";
import { rainStudyImage } from "./landscape";
import { illustrate, pictureById, tinted } from "./pictures";

/**
 * What approving a prepared draft leaves behind in the demo, and how each surface reads it. An approved attempt is one simulated
 * execution with one output; everything the result page, the iteration card, the acceptance review and the Main revision show is
 * derived from the stored draft, so a reload rebuilds the same records and nothing is ever copied from another attempt.
 */

type Schemas = components["schemas"];

/** How a run on established Main began: from which revision, by which way, and what it changed. */
export interface RunOrigin {
  kind: "apply" | "again" | "elsewhere" | "adapt";
  /** The revision it began from. */
  base: number;
  /** The result that revision came from. */
  from: string;
  /** What it changed, in words. Run again changes nothing. */
  change: string[];
  /** The seed the run took effect with, where it is the one of the result it was adapted from. */
  seed?: string;
}

/** One approved attempt as the session keeps it: the draft exactly as it was approved. */
export interface StoredAttempt {
  id: string;
  draft: Draft;
  fingerprint: string;
  /** How many conversation records existed when it was approved. */
  position: number;
  /** Present for a run on established Main; a draft approved while Main was empty has none. */
  run?: RunOrigin;
  /** The simulated render failed: the attempt keeps its record and no picture. */
  failed?: boolean;
}

const RUN_CONFIG_VERSION = "demo-config";
const EVALUATION_VERSION = "demo";

/** A short, stable stand-in for the identity of some bytes: the same text always names the same identity. */
function hash(text: string): string {
  let value = 0x811c9dc5;
  for (let index = 0; index < text.length; index += 1) value = Math.imul(value ^ text.charCodeAt(index), 0x01000193) >>> 0;
  return value.toString(16).padStart(8, "0");
}

/** The filename every picture chosen for a role is recorded under, so a different choice keeps the name and changes the identity. */
export const filenameFor = (role: string) => `${role.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "input"}-reference.png`;

/** The identity of the chosen picture's bytes. */
export const identityOf = (pictureId: string) => `demo-bytes:${hash(pictureById(pictureId)?.src ?? pictureId)}`;

/** What makes a run its own: the request alone for a draft approved on empty Main, and the run itself for each one made on established Main. */
const identityKey = (attempt: StoredAttempt) => (attempt.run ? `${attempt.fingerprint}#${attempt.id}` : attempt.fingerprint);

/** The seed the attempt took effect with: the typed one, kept as a number, or a draw of its own for a random policy. */
export function effectiveSeed(attempt: StoredAttempt): string {
  const { draft } = attempt;
  if (attempt.run?.seed !== undefined) return attempt.run.seed;
  if (draft.seedPolicy === "fixed") return draft.seed.trim().replace(/^0+(?=\d)/, "");
  return String(parseInt(hash(identityKey(attempt)), 16) % 1_000_000);
}

/** The picture a set of choices draws: the workflow's own, tinted when the tint is on. */
export function pictureOf(draft: Draft, seed: number): string {
  const picture =
    draft.fixture === "rain-study"
      ? rainStudyImage
      : illustrate({
          composition: draft.choices["Composition"],
          palette: draft.choices["Palette"],
          texture: draft.without.includes("Texture") || draft.drop.includes("Texture") ? null : draft.choices["Texture"],
          grain: draft.grain === null ? 0 : Number(draft.grain),
          seed,
        });
  return withEffects(draft.tint ? tinted(picture) : picture, draft.adapted ?? {});
}

/** The picture an approved draft produced, or null for a run that failed. */
export function resultPicture(attempt: StoredAttempt): string | null {
  return attempt.failed ? null : pictureOf(attempt.draft, Number(effectiveSeed(attempt)));
}

const choiceName = (role: string, pictureId: string) => pictureById(pictureId)?.name ?? `${role} ${pictureId}`;

const FAILURE = "The simulated render failed. Nothing was published and Main is unchanged.";

/** What the rain study's own record says besides the seed, which a run of its workflow carries over unchanged. */
const RAIN_SETTINGS = [
  { name: "steps", requested: "28", effective: "28" },
  { name: "size", requested: "1024 × 640", effective: "1024 × 640" },
];

/** The iteration record the card and the Main strip read. `parent` is the identity of the record the run began from, when it began from one. */
export function recordOf(attempt: StoredAttempt, number: number, observations: Observation[] = [], parent = attempt.run ? `it-${attempt.run.from}` : null): IterationRecord {
  const { draft, run } = attempt;
  const chosen = draft.roles.flatMap((role) => (draft.choices[role] === undefined ? [] : [{ role, id: draft.choices[role] }]));
  const labels = [...chosen.map(({ role, id }) => ({ label: `${role}: ${choiceName(role, id)}` })), ...(draft.grain === null ? [] : [{ label: `Film grain ${draft.grain}` }])];
  const seed = effectiveSeed(attempt);
  const words = run?.kind === "again" ? ["Run again with the same settings"] : (run?.change ?? []);
  const picture = resultPicture(attempt);
  return {
    id: `it-${attempt.id}`,
    title: `Result ${number}`,
    request: {
      text: run
        ? run.kind === "again"
          ? `Run again from Main revision ${run.base} with its settings.`
          : run.kind === "adapt"
            ? `Adapted onto Main revision ${run.base}: ${words.join("; ")}.`
            : `${run.kind === "elsewhere" ? "Simulated competing change on Main revision" : "Directed on Main revision"} ${run.base}: ${words.join("; ")}.`
        : `Prepared on Main: ${labels.map((each) => each.label).join(", ")}.`,
    },
    parent: parent === null ? { kind: "empty_origin" } : { kind: "iteration", id: parent, workflow_version: RUN_CONFIG_VERSION },
    changes: run ? { requested: words.map((label) => ({ label })), applied: failedOr(attempt, words) } : { requested: labels, applied: labels },
    inputs: chosen.map(({ role, id }) => ({ role, identity: identityOf(id), filename: filenameFor(role) })),
    settings: [
      { name: "sampler", requested: samplerLabel(draft.sampler), effective: samplerLabel(draft.sampler) },
      ...(draft.grain === null ? [] : [{ name: "grain", requested: draft.grain, effective: draft.grain }]),
      ...(draft.tint ? [{ name: "tint", requested: "red", effective: "red" }] : []),
      { name: "seed", requested: draft.seedPolicy === "fixed" ? draft.seed.trim() : "random draw", effective: seed },
      ...(draft.fixture === "rain-study" ? RAIN_SETTINGS : []),
    ],
    execution: attempt.failed ? { status: "failed", summary: FAILURE } : { status: "succeeded" },
    output: picture === null ? { state: "none" } : { state: "retained", identity: `demo-output:${hash(identityKey(attempt))}`, url: picture },
    assessment: observations.length === 0 ? { kind: "absent" } : { kind: "observed", observations },
  };
}

/** What a failed run applied: nothing. */
const failedOr = (attempt: StoredAttempt, words: string[]) => (attempt.failed ? [] : words.map((label) => ({ label })));

/** The attempt's one output: scored with its picture, or a render that failed and made none. */
function slotOf(attempt: StoredAttempt): Schemas["ScoredSlot"] | Schemas["RenderFailedSlot"] {
  const picture = resultPicture(attempt);
  if (picture === null) return { slot_id: "output-1", index: 1, status: "render_failed" };
  return { slot_id: "output-1", index: 1, status: "scored", scores: {}, image: { kind: "available", url: picture } };
}

const positionOf = (attempt: StoredAttempt) => ({ kind: "at_revision", revision: attempt.position }) as const;

/** The workflow as it stood when approved: its steps by their exact types and titles. */
function graphOf(draft: Draft): Schemas["WorkflowGraph"] {
  return {
    nodes: draft.steps.map((step, index) => ({ id: String(index + 1), type: step.type, title: step.title })),
    links: [],
    image_slots: draft.roles,
  };
}

export const linkOf = (attemptId: string) => `/results/${attemptId}`;

/** `branchable`: the result may be branched from, which the demo offers once Main has a revision and the run kept a picture. */
export function attemptView(attempt: StoredAttempt, branchable = false): Schemas["AttemptView"] {
  const slot = slotOf(attempt);
  return {
    attempt_id: attempt.id,
    state: "complete",
    failed: attempt.failed === true,
    run_config_version: RUN_CONFIG_VERSION,
    seeds: [Number(effectiveSeed(attempt))],
    output_count: 1,
    bindings: [],
    link: linkOf(attempt.id),
    conversation_position: positionOf(attempt),
    can_fork: branchable && attempt.failed !== true,
    error_details: attempt.failed ? { state: "recorded", phase: "render", code: "simulated_failure", message: FAILURE, node_id: null, prose: null } : { state: "not_recorded" },
    explanation: null,
    result: { evaluation_version: EVALUATION_VERSION, evidence: { kind: "unrecorded" }, slots: [slot], conversation_position: positionOf(attempt), checks: {} },
  };
}

const sourceOf = (attempt: StoredAttempt) =>
  ({ attempt_id: attempt.id, link: linkOf(attempt.id), conversation_position: positionOf(attempt) }) satisfies Schemas["RevisionSource"];

/** What accepting the attempt makes Main's revision: that attempt's own picture, workflow and source. */
export function revisionView(attempt: StoredAttempt, number: number): Schemas["RevisionView"] {
  return {
    number,
    commit: `demo-${attempt.id}`,
    run_config_version: RUN_CONFIG_VERSION,
    evaluation_version: EVALUATION_VERSION,
    workflow: graphOf(attempt.draft),
    checks: {},
    source: sourceOf(attempt),
    outputs: [slotOf(attempt)],
  };
}

/** The review of a result Main already has a revision beside: refused with the studio's own reason, so the result is only retained. */
export function retainedReview(attemptId: string, position: number, mainRevision: number): Schemas["AcceptanceReview"] {
  return {
    attempt_id: attemptId,
    source: { attempt_id: attemptId, link: linkOf(attemptId), conversation_position: { kind: "at_revision", revision: position } },
    offer: { kind: "refused", refusals: [{ kind: "main_has_revision", revision: mainRevision, message: `Main already has revision ${mainRevision}, so this result cannot be accepted.` }] },
    evidence: null,
  };
}

/** The acceptance review: offered while Main has no revision, refused with the studio's own reason once it has one. `mainRevision` is the revision the result stands at: the one it made, or else the latest. */
export function acceptanceOf(attempt: StoredAttempt, mainRevision: number | null): Schemas["AcceptanceReview"] {
  if (mainRevision !== null) return retainedReview(attempt.id, attempt.position, mainRevision);
  return {
    attempt_id: attempt.id,
    source: sourceOf(attempt),
    offer: { kind: "acceptable" },
    evidence: {
      run_config_version: RUN_CONFIG_VERSION,
      evaluation_version: EVALUATION_VERSION,
      workflow: graphOf(attempt.draft),
      checks: {},
      slots: [slotOf(attempt)],
      warnings: [],
      review_token: `demo-review-${attempt.id}`,
    },
  };
}

/** What differs between two results, as short statements: settings by name and inputs by role. Nothing that is the same is listed. */
export function differences(earlier: IterationRecord, later: IterationRecord): string[] {
  const words: string[] = [];
  const names = [...new Set([...earlier.settings, ...later.settings].map((setting) => setting.name))];
  for (const name of names) {
    const before = earlier.settings.find((setting) => setting.name === name)?.effective ?? "not recorded";
    const after = later.settings.find((setting) => setting.name === name)?.effective ?? "not recorded";
    if (before !== after) words.push(`${name} ${before} became ${after}`);
  }
  const roles = [...new Set([...earlier.inputs, ...later.inputs].map((input) => input.role.toLowerCase()))];
  for (const role of roles) {
    const before = earlier.inputs.find((input) => input.role.toLowerCase() === role)?.identity;
    const after = later.inputs.find((input) => input.role.toLowerCase() === role)?.identity;
    if (before !== after) words.push(`${role} input bytes differ`);
  }
  return words;
}
