import type { components } from "../api/schema";
import type { IterationRecord, Observation } from "../iteration";
import { glassed, type GlassLook, rained } from "./effects";

/**
 * The demo's scripted exploration from an earlier result: six iterations in two runs of three, in a fixed order, each a synthetic
 * picture drawn over the starting one. It is a demo scenario: nothing is rendered, the scores are scripted and no claim is made
 * about how a real engine would behave. Everything an iteration shows is derived from its place in this script and the origin it
 * began from, so a reload rebuilds the same results.
 */

type Schemas = components["schemas"];

export const GOAL = "Try a glass distortion over the starting picture, and keep the effect only if it reads clearly.";

/** The budget, stated as the scenario it is. */
export const BUDGET = "Up to 6 simulated iterations in 2 runs of 3. Nothing is rendered, so it costs nothing.";

export const ALLOWED = "Only the glass and rain effects laid over the picture. The inputs and settings stay as recorded.";

export const MEASUREMENTS = [
  { value: "distortion", label: "Distortion match (scripted score)" },
  { value: "none", label: "Do not measure" },
];

/** An effect a finding's evidence can show, for an adaptation to carry onto another picture. */
export type Effect = "glass" | "rain";

interface Step {
  name: string;
  run: number;
  /** The step this one built on, by its number in the script; none means the origin itself. */
  parent: number | null;
  effects: string[];
  /** The effects its picture shows. */
  evidence: Effect[];
  picture: (start: string) => string;
  /** The scripted assessment. */
  outcome: Observation["outcome"];
}

const apply = (look: GlassLook, rain?: 1 | 2 | 3) => (start: string) => glassed(rain ? rained(start, rain) : start, look);

/** The six iterations: glass distortion, the strongest rain, rain and glass together, then three variations on the glass. */
export const SCRIPT: readonly Step[] = [
  { name: "Glass distortion", run: 1, parent: null, effects: ["Reeded glass laid over the picture"], evidence: ["glass"], picture: apply("reeded"), outcome: { kind: "scored", value: 0.41 } },
  { name: "Strongest rain", run: 1, parent: null, effects: ["Heavy rain streaks and a cool wash"], evidence: ["rain"], picture: (start) => rained(start, 3), outcome: { kind: "scored", value: 0.77 } },
  { name: "Rain and glass together", run: 1, parent: 2, effects: ["Rain streaks", "Reeded glass over the rain"], evidence: ["rain", "glass"], picture: (start) => glassed(rained(start, 2), "reeded"), outcome: { kind: "scored", value: 0.68 } },
  { name: "Frosted glass", run: 2, parent: 1, effects: ["Frosted glass in place of reeded"], evidence: ["glass"], picture: apply("frosted"), outcome: { kind: "scored", value: 0.52 } },
  { name: "Wavy glass", run: 2, parent: 1, effects: ["Wavy glass in place of reeded"], evidence: ["glass"], picture: apply("wavy"), outcome: { kind: "unjudged" } },
  { name: "Smoked glass", run: 2, parent: 4, effects: ["Smoked glass over the frosted pane"], evidence: ["glass"], picture: (start) => glassed(glassed(start, "frosted"), "smoked"), outcome: { kind: "scored", value: 0.58 } },
];

export const RUNS = [...new Set(SCRIPT.map((step) => step.run))];

/** What an iteration is made of: its place in the script, so its identity never depends on who asked. */
export const exploredId = (forkId: string, index: number) => `${forkId}-x${index + 1}`;

export const DEMO_CONFIG = "demo-config";

const observationOf = (step: Step, measure: string): Observation[] => (measure === "none" ? [] : [{ name: "Distortion match", outcome: step.outcome }]);

/** How an assessment reads on a card. */
export function outcomeWords(record: IterationRecord): string {
  if (record.assessment.kind === "absent") return "Not measured";
  const [first] = record.assessment.observations;
  switch (first?.outcome.kind) {
    case "scored":
      return `Score ${first.outcome.value.toFixed(2)}`;
    case "unjudged":
      return "Unjudged";
    case "failed":
      return "Assessment failed";
    default:
      return "Not measured";
  }
}

/** How the selected iteration's measurement reads in a sentence, from its record alone. */
function measurementWords(record: IterationRecord): string {
  if (record.assessment.kind === "absent") return "It was not measured, so there is no score to report.";
  const [first] = record.assessment.observations;
  switch (first?.outcome.kind) {
    case "scored":
      return `Its scripted ${first.name} score is ${first.outcome.value.toFixed(2)}; that score is the only measurement reported.`;
    case "unjudged":
      return `Its ${first.name} was not judged, so there is no score to report.`;
    case "failed":
      return `Its ${first.name} assessment failed, so there is no score to report.`;
    default:
      return "It was not measured, so there is no score to report.";
  }
}

/** The scripted answer about the selected iteration: what it changed and what was reported, never a figure the record lacks. */
export function selectedReply(entry: Pick<ExploredEntry, "name" | "run" | "record">): string {
  const changes = entry.record.changes.applied.map((each) => each.label).join("; ");
  return `You have selected ${entry.name}, from run ${entry.run}. Its recorded change: ${changes === "" ? "none recorded" : changes}. ${measurementWords(entry.record)} The demo makes no other claim about it.`;
}

/** One iteration as the exploration keeps it: the record, its picture and what it was built on. */
export interface ExploredEntry {
  id: string;
  index: number;
  link: string;
  name: string;
  run: number;
  picture: string;
  record: IterationRecord;
  /** The identifier of what it was built on: another iteration, or the origin result. */
  parent: string;
}

/** The iteration `index` of the fork `forkId`, began from `origin`'s record and built on what the script says it built on. */
export function explored(forkId: string, index: number, origin: IterationRecord, originName: string, goal: string, measure: string): ExploredEntry {
  const step = SCRIPT[index] as Step;
  const id = exploredId(forkId, index);
  const start = origin.output.state === "retained" ? origin.output.url : "";
  const picture = step.picture(start);
  const built = step.parent === null ? origin.id.replace(/^it-/, "") : exploredId(forkId, step.parent - 1);
  const record: IterationRecord = {
    id: `it-${id}`,
    title: step.name,
    request: { text: `Explore from ${originName}: ${goal.trim() === "" ? "no goal written" : goal.trim()}` },
    parent: { kind: "iteration", id: `it-${built}`, workflow_version: DEMO_CONFIG },
    changes: { requested: step.effects.map((label) => ({ label })), applied: step.effects.map((label) => ({ label })) },
    inputs: origin.inputs,
    settings: origin.settings,
    execution: { status: "succeeded" },
    output: { state: "retained", identity: `demo-output:${id}`, url: picture },
    assessment: observationOf(step, measure).length === 0 ? { kind: "absent" } : { kind: "observed", observations: observationOf(step, measure) },
  };
  return { id, index, link: `/results/${id}`, name: step.name, run: step.run, picture, record, parent: built };
}

/** What the studio serves for an iteration's result page: complete, one scored output, and branchable. */
export function exploredView(entry: Pick<ExploredEntry, "id" | "picture" | "link">, position: Schemas["AttemptView"]["conversation_position"]): Schemas["AttemptView"] {
  const slot = { slot_id: "output-1", index: 1, status: "scored", scores: {}, image: { kind: "available", url: entry.picture } } satisfies Schemas["ScoredSlot"];
  return {
    attempt_id: entry.id,
    state: "complete",
    failed: false,
    run_config_version: DEMO_CONFIG,
    seeds: [],
    output_count: 1,
    bindings: [],
    link: entry.link,
    conversation_position: position,
    can_fork: true,
    error_details: { state: "not_recorded" },
    explanation: null,
    result: { evaluation_version: "demo", evidence: { kind: "unrecorded" }, slots: [slot], conversation_position: position, checks: {} },
  };
}
