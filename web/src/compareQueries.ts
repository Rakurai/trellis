import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { runsKey } from "./runQueries";

/**
 * The comparison as the studio sends it. An automatic base states its basis; an unavailable base, empty edits and a missing
 * diff each keep their own reason and never read as an empty change list.
 */
export type ComparisonPage = components["schemas"]["ComparisonView"];
export type ComparisonBase = ComparisonPage["base"];
export type ComparisonEdits = ComparisonPage["edits"];
export type ComparisonDiff = ComparisonPage["diff"];
export type ComparedMeasure = ComparisonPage["measures"][number];
export type MeasureSide = ComparedMeasure["selected"];

/** The comparison of one experiment, keyed by run, commit and base; an automatic base has its own key. */
export const comparisonKey = (runId: string, commit: string, base: string | null) => [...runsKey, runId, commit, "comparison", base ?? "measured-parent"] as const;

/** The selected experiment against its measured parent, or against `base` when a commit is chosen. A failed read throws the studio's words. */
export function useComparison(runId: string, commit: string, base: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: comparisonKey(runId, commit, base),
    queryFn: async (): Promise<ComparisonPage> => {
      const { data, error } = await api.GET("/api/project/runs/{run_id}/experiments/{commit}/comparison", {
        params: { path: { run_id: runId, commit }, query: base === null ? {} : { base } },
      });
      if (error || !data) throw new Error(failureMessage(error, "The comparison did not load."));
      return data;
    },
  });
}
