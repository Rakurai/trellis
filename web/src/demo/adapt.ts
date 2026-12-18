import type { IterationRecord } from "../iteration";
import { type Effects, type GlassLook, withEffects } from "./effects";
import { DEMO_CONFIG, type Effect } from "./explore";

/**
 * The demo's scripted adaptation of an earlier finding onto current Main: three candidates, one for each arrival of the clock, each
 * the chosen effect laid over Main's own picture at a different strength. It is a demo scenario: nothing is rendered. Everything a
 * candidate shows derives from its place in this script, the effects chosen and the Main it was adapted to, so a reload rebuilds
 * the same candidates.
 */

export const EFFECT_NAMES: Record<Effect, string> = { glass: "Glass", rain: "Rain" };

const GLASS: readonly { look: GlassLook; words: string }[] = [
  { look: "frosted", words: "Frosted glass, light" },
  { look: "reeded", words: "Reeded glass, medium" },
  { look: "smoked", words: "Smoked glass, strong" },
];
const STRENGTH = ["Light", "Steady", "Heavy"] as const;

export const TOTAL = GLASS.length;

export const budgetWords = (revision: number) => `Budget: ${TOTAL} simulated candidates, one at a time, adapted to Main revision ${revision}. Nothing is rendered, so it costs nothing.`;

/** What each candidate of an adaptation lays over Main's picture. Where only rain is chosen, its strength is what varies. */
export function effectsOf(chosen: readonly Effect[], index: number): Effects {
  const glass = chosen.includes("glass") ? GLASS[index]?.look : undefined;
  const rain = chosen.includes("rain") ? (glass ? 2 : ((index + 1) as 1 | 2 | 3)) : undefined;
  return { ...(glass ? { glass } : {}), ...(rain ? { rain } : {}) };
}

/** The words for what a candidate applies, one line for each effect. */
export function appliedWords(chosen: readonly Effect[], index: number): string[] {
  return [
    ...(chosen.includes("glass") ? [`${GLASS[index]?.words} laid over Main's picture`] : []),
    ...(chosen.includes("rain") ? [`Rain streaks${chosen.includes("glass") ? "" : `, ${STRENGTH[index]?.toLowerCase()}`} laid over Main's picture`] : []),
  ];
}

/** What a candidate is called: its glass, or its rain where there is no glass. */
const nameOf = (chosen: readonly Effect[], index: number) => (chosen.includes("glass") ? `${GLASS[index]?.words.split(",")[0]}${chosen.includes("rain") ? " with rain" : ""}` : `${STRENGTH[index]} rain`);

/** The Main a session was adapted to: its result, picture and the revision it made. */
export interface AdaptedTo {
  revision: number;
  name: string;
  picture: string;
  record: IterationRecord;
}

/** One candidate as the session keeps it: the record, its picture and the effects it carries. */
export interface AdaptedEntry {
  id: string;
  index: number;
  link: string;
  name: string;
  picture: string;
  record: IterationRecord;
  effects: Effects;
  /** The effects it applies, in words. */
  applied: string[];
  /** The result of Main it was adapted to. */
  parent: string;
  /** The session it came from, and the Main revision that session was adapted to. */
  round: number;
  adaptedTo: number;
}

export const adaptedId = (integrationId: string, round: number, index: number) => `${integrationId}-r${round}-c${index + 1}`;

/** The candidate `index` of the session `round` of an integration, adapting `finding` onto `main`. */
export function adaptedEntry(integrationId: string, round: number, index: number, chosen: readonly Effect[], main: AdaptedTo, finding: string): AdaptedEntry {
  const id = adaptedId(integrationId, round, index);
  const effects = effectsOf(chosen, index);
  const picture = withEffects(main.picture, effects);
  const applied = appliedWords(chosen, index);
  const name = nameOf(chosen, index);
  const labels = applied.map((label) => ({ label }));
  const record: IterationRecord = {
    id: `it-${id}`,
    title: name,
    request: { text: `Adapt ${finding} onto ${main.name}: ${applied.join("; ")}` },
    parent: { kind: "iteration", id: main.record.id, workflow_version: DEMO_CONFIG },
    changes: { requested: labels, applied: labels },
    inputs: main.record.inputs,
    settings: main.record.settings,
    execution: { status: "succeeded" },
    output: { state: "retained", identity: `demo-output:${id}`, url: picture },
    assessment: { kind: "absent" },
  };
  return { id, index, link: `/results/${id}`, name, picture, record, effects, applied, parent: main.record.id.replace(/^it-/, ""), round, adaptedTo: main.revision };
}
