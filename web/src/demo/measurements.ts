import type { Observation } from "../iteration";

/**
 * The measurements the demo can take of a retained result, each scripted: what its button is called, what it measures and what it
 * says. They cover the three outcomes that must read differently: a measured zero, an image the evaluator kept without judging,
 * and an assessment that itself failed. Asking for one renders nothing and publishes nothing.
 */
export interface Measurement {
  id: string;
  /** The button that asks for it. */
  button: string;
  observation: Observation;
}

export const MEASUREMENTS: Measurement[] = [
  { id: "silhouette", button: "Measure silhouette match", observation: { name: "Silhouette match", outcome: { kind: "scored", value: 0 } } },
  { id: "palette", button: "Measure palette distance", observation: { name: "Palette distance", outcome: { kind: "unjudged" } } },
  { id: "detail", button: "Measure fine detail", observation: { name: "Fine detail", outcome: { kind: "failed", reason: "The measurement could not be completed." } } },
];

/** The observations for the measurements asked for, in the order they were asked. An id the demo no longer knows is skipped. */
export const observationsFor = (asked: readonly string[]): Observation[] =>
  asked.flatMap((id) => {
    const found = MEASUREMENTS.find((each) => each.id === id);
    return found ? [found.observation] : [];
  });
