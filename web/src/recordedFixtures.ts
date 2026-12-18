import type { components } from "./api/schema";

type Schemas = components["schemas"];

/**
 * A recorded experiment as the studio sends it, typed from the generated contract so a new or retired field is a type error
 * here instead of a silent gap in a test. Each default states nothing: no narrative, no metric, no abandonment, no manifest.
 */
export function experimentView(fields: Partial<Schemas["ExperimentView"]> & Pick<Schemas["ExperimentView"], "run" | "commit" | "experiment">): Schemas["ExperimentView"] {
  return {
    outcome: "measured",
    eligible: true,
    hypothesis: null,
    lesson: null,
    metrics: [],
    abandonment: null,
    manifest: null,
    image: { status: "unavailable", reason: "not_recorded", message: "No image was recorded." } as Schemas["ExperimentView"]["image"],
    outputs: [],
    ...fields,
  };
}

/** A run's list entry for one experiment: its outcome and eligibility are separate facts. */
export function experimentEntry(commit: string, experiment: string, fields: Partial<Schemas["ExperimentEntry"]> = {}): Schemas["ExperimentEntry"] {
  return { commit, experiment, outcome: "measured", eligible: true, ...fields };
}

/** A metric side the record measured, zero included, or one its set omits. */
export const measured = (value: number): Schemas["MeasureTaken"] => ({ status: "measured", value });
export const notMeasured: Schemas["MeasureUnavailable"] = { status: "unavailable" };
