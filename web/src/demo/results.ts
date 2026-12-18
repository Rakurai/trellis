import type { components } from "../api/schema";
import type { IterationRecord } from "../iteration";
import { type Draft, samplerLabel } from "./draft";
import { illustrate, pictureById } from "./pictures";

/**
 * What approving a prepared draft leaves behind in the demo, and how each surface reads it. An approved attempt is one simulated
 * execution with one output; everything the result page, the iteration card, the acceptance review and the Main revision show is
 * derived from the stored draft, so a reload rebuilds the same records and nothing is ever copied from another attempt.
 */

type Schemas = components["schemas"];

/** One approved attempt as the session keeps it: the draft exactly as it was approved. */
export interface StoredAttempt {
  id: string;
  draft: Draft;
  fingerprint: string;
  /** How many conversation records existed when it was approved. */
  position: number;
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

/** The seed the attempt took effect with: the typed one, kept as a number, or a repeatable draw for a random policy. */
export function effectiveSeed(draft: Draft, fingerprint: string): string {
  if (draft.seedPolicy === "fixed") return draft.seed.trim().replace(/^0+(?=\d)/, "");
  return String(parseInt(hash(fingerprint), 16) % 1_000_000);
}

/** The picture an approved draft produced. */
export function resultPicture(attempt: StoredAttempt): string {
  const { draft } = attempt;
  return illustrate({
    composition: draft.choices["Composition"],
    palette: draft.choices["Palette"],
    texture: draft.choices["Texture"],
    grain: draft.grain === null ? 0 : Number(draft.grain),
    seed: Number(effectiveSeed(draft, attempt.fingerprint)),
  });
}

const choiceName = (role: string, pictureId: string) => pictureById(pictureId)?.name ?? `${role} ${pictureId}`;

/** The iteration record the card and the Main strip read. */
export function recordOf(attempt: StoredAttempt, number: number): IterationRecord {
  const { draft } = attempt;
  const chosen = draft.roles.flatMap((role) => (draft.choices[role] === undefined ? [] : [{ role, id: draft.choices[role] }]));
  const labels = [...chosen.map(({ role, id }) => ({ label: `${role}: ${choiceName(role, id)}` })), ...(draft.grain === null ? [] : [{ label: `Film grain ${draft.grain}` }])];
  const seed = effectiveSeed(draft, attempt.fingerprint);
  return {
    id: `it-${attempt.id}`,
    title: `Result ${number}`,
    request: { text: `Prepared on Main: ${labels.map((each) => each.label).join(", ")}.` },
    parent: { kind: "empty_origin" },
    changes: { requested: labels, applied: labels },
    inputs: chosen.map(({ role, id }) => ({ role, identity: identityOf(id), filename: filenameFor(role) })),
    settings: [
      { name: "sampler", requested: samplerLabel(draft.sampler), effective: samplerLabel(draft.sampler) },
      ...(draft.grain === null ? [] : [{ name: "grain", requested: draft.grain, effective: draft.grain }]),
      { name: "seed", requested: draft.seedPolicy === "fixed" ? draft.seed.trim() : "random draw", effective: seed },
    ],
    execution: { status: "succeeded" },
    output: { state: "retained", identity: `demo-output:${hash(attempt.fingerprint)}`, url: resultPicture(attempt) },
    assessment: { kind: "absent" },
  };
}

const slotOf = (attempt: StoredAttempt) =>
  ({
    slot_id: "output-1",
    index: 1,
    status: "scored",
    scores: {},
    image: { kind: "available", url: resultPicture(attempt) },
  }) satisfies Schemas["ScoredSlot"];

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

export function attemptView(attempt: StoredAttempt): Schemas["AttemptView"] {
  const slot = slotOf(attempt);
  return {
    attempt_id: attempt.id,
    state: "complete",
    failed: false,
    run_config_version: RUN_CONFIG_VERSION,
    seeds: [Number(effectiveSeed(attempt.draft, attempt.fingerprint))],
    output_count: 1,
    bindings: [],
    link: linkOf(attempt.id),
    conversation_position: positionOf(attempt),
    can_fork: false,
    error_details: { state: "not_recorded" },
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

/** The acceptance review: offered while Main has no revision, refused with the studio's own reason once it has one. */
export function acceptanceOf(attempt: StoredAttempt, mainRevision: number | null): Schemas["AcceptanceReview"] {
  if (mainRevision !== null)
    return {
      attempt_id: attempt.id,
      source: sourceOf(attempt),
      offer: { kind: "refused", refusals: [{ kind: "main_has_revision", revision: mainRevision, message: `Main already has revision ${mainRevision}, so this result cannot be accepted.` }] },
      evidence: null,
    };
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
