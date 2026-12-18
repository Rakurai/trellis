import { createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";

/** One change to a workflow, in the words the producer stated it. */
export interface IterationChange {
  label: string;
}

/** Where an iteration started: an earlier iteration with the workflow version it ran, or the empty origin of a first iteration. */
export type IterationParent = { kind: "iteration"; id: string; workflow_version: string } | { kind: "empty_origin" };

/** An input by the role it played, with the exact identity of what was used and the name it carried. */
export interface IterationInput {
  role: string;
  identity: string;
  filename: string;
}

/** A setting as requested and as it took effect, as text; a resolved seed differs from the value that asked for it. */
export interface IterationSetting {
  name: string;
  requested: string;
  effective: string;
}

export type IterationExecution = { status: "succeeded" } | { status: "failed"; summary: string };

/** The output as retained, as unavailable with its identity kept, or as never retained. */
export type IterationOutput =
  | { state: "retained"; identity: string; url: string }
  | { state: "unavailable"; identity: string }
  | { state: "none" };

/** What one measurement said: a score (zero is a score), that the evaluator kept the image and judged nothing, or that the assessment itself failed. */
export type ObservationOutcome = { kind: "scored"; value: number } | { kind: "unjudged" } | { kind: "failed"; reason: string };

/** One requested measurement of a retained output, named by what it measured. */
export interface Observation {
  name: string;
  outcome: ObservationOutcome;
}

/** Absent until a measurement is requested: an unmeasured image is not a failure. Observations accumulate and keep their order. */
export type IterationAssessment = { kind: "absent" } | { kind: "observed"; observations: Observation[] };

/** The frontend's reading of one iteration; the producer's wire format is not fixed by this type. */
export interface IterationRecord {
  /** Exact identity, apart from the display title. */
  id: string;
  title: string;
  request: { text: string };
  parent: IterationParent;
  changes: { requested: IterationChange[]; applied: IterationChange[] };
  inputs: IterationInput[];
  settings: IterationSetting[];
  execution: IterationExecution;
  output: IterationOutput;
  assessment: IterationAssessment;
}

/** The one seam through which a producer's record reaches a result surface, keyed by the surface's own address. */
export interface IterationSource {
  read(attemptId: string): Promise<IterationRecord>;
}

/** The supplied source, or null while no producer is connected. */
export const IterationContext = createContext<IterationSource | null>(null);

/** The query key of an attempt's iteration record, for a composition that changes a record and needs it read again. */
export const iterationKey = ["iteration"] as const;

/**
 * The attempt's iteration record. With no source supplied the query stays disabled: nothing is read, shown or reported.
 * A supplied source that fails reports its error.
 */
export function useIteration(attemptId: string | null) {
  const source = useContext(IterationContext);
  return useQuery({
    queryKey: [...iterationKey, attemptId ?? ""],
    enabled: source !== null && attemptId !== null,
    queryFn: () => {
      if (source === null) throw new Error("No iteration source is connected.");
      return source.read(attemptId ?? "");
    },
  });
}
