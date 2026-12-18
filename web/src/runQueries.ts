import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

/** A run as the studio sends it: its baseline is either measured or not recorded, and the two never read as one another. */
export type RunThread = components["schemas"]["RunView"];
export type RunBaseline = RunThread["baseline"];

/** What the experiment page shows in the image's place. Available and unavailable stay distinct; the words are the studio's. */
export type RetainedImage = components["schemas"]["ExperimentView"]["image"];

/** What the manifest records for one output slot, as stated and apart from whether its image can be shown. */
export type OutputEvidence = components["schemas"]["OutputEvidence"];

/** One output slot of the experiment, as the producer identified it. Its image is its own and never a neighbor's. */
export type RetainedOutput = components["schemas"]["ExperimentOutput"];

/** What the record's manifest states about the whole result. */
export type RecordedManifest = components["schemas"]["RecordedManifest"];

/** One metric of the record: its name and the before and after values, each measured or not measured. */
export type RecordedMetric = components["schemas"]["Metric"];

export type ExperimentPage = components["schemas"]["ExperimentView"];

/** A run's measured baseline in the shape of an experiment page, with the same image and output-slot cases. */
export type BaselinePage = components["schemas"]["BaselineView"];

/** The baseline address either holds a baseline or the studio says why it holds none. A failed read is an error, not either. */
export type BaselineResult = { kind: "found"; page: BaselinePage } | { kind: "missing"; words: string };

/** Every query about an external target's recorded runs starts with this. */
export const runsKey = ["runs"] as const;
export const runListKey = [...runsKey, "list"] as const;
export const experimentKey = (runId: string, commit: string) => [...runsKey, runId, commit] as const;
export const baselineKey = (runId: string) => [...runsKey, runId, "baseline"] as const;

/** The target's run threads in the studio's order. A failed read throws the studio's words and never reads as an empty project. */
export function useRunList() {
  const api = useApi();
  return useQuery({
    queryKey: runListKey,
    queryFn: async (): Promise<RunThread[]> => {
      const { data, error } = await api.GET("/api/project/runs");
      if (error || !data) throw new Error(failureMessage(error, "The runs did not load."));
      return data.runs;
    },
  });
}

/** The experiment the address names, or the studio's words when the address names no run or no such experiment there. */
export function useExperiment(runId: string, commit: string) {
  const api = useApi();
  return useQuery({
    queryKey: experimentKey(runId, commit),
    queryFn: async (): Promise<ExperimentPage> => {
      const { data, error } = await api.GET("/api/project/runs/{run_id}/experiments/{commit}", {
        params: { path: { run_id: runId, commit } },
      });
      if (error || !data) throw new Error(failureMessage(error, "The experiment did not load."));
      return data;
    },
  });
}

/** The baseline the address names. A run with none is the studio's explanation, kept apart from a read that failed. */
export function useBaseline(runId: string) {
  const api = useApi();
  return useQuery({
    queryKey: baselineKey(runId),
    queryFn: async (): Promise<BaselineResult> => {
      const { data, error } = await api.GET("/api/project/runs/{run_id}/baseline", { params: { path: { run_id: runId } } });
      if (data) return { kind: "found", page: data };
      if (typeof error === "object" && error !== null && "error" in error && error.error.kind === "baseline_not_found") {
        return { kind: "missing", words: failureMessage(error, "This run records no baseline.") };
      }
      throw new Error(failureMessage(error, "The baseline did not load."));
    },
  });
}
