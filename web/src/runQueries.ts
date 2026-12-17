import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

export type RunThread = components["schemas"]["RunView"];
type ExperimentRecord = components["schemas"]["ExperimentView"];

/** What the experiment page shows in the image's place. Available and unavailable stay distinct; the words are the studio's. */
export type RetainedImage = { kind: "available"; url: string } | { kind: "unavailable"; reason: string; words: string };

/** One output slot of the experiment, as the producer identified it. Its image is its own and never a neighbor's. */
export type RetainedOutput = { replica: number; node: string; index: number; result: string; image: RetainedImage };

export type ExperimentPage = {
  run: ExperimentRecord["run"];
  commit: string;
  experiment: string;
  /** The producer's own label, as recorded. */
  outcome: string;
  image: RetainedImage;
  /** Every slot in the wire's order; empty where the studio sent none. */
  outputs: RetainedOutput[];
};

/** Every query about an external target's recorded runs starts with this. */
export const runsKey = ["runs"] as const;
export const runListKey = [...runsKey, "list"] as const;
export const experimentKey = (runId: string, commit: string) => [...runsKey, runId, commit] as const;

/** The one place the wire's image union becomes the view model's. */
function decodeImage(image: ExperimentRecord["image"]): RetainedImage {
  return image.status === "available" ? { kind: "available", url: image.url } : { kind: "unavailable", reason: image.reason, words: image.message };
}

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
      const outputs = (data.outputs ?? []).map((output) => ({
        replica: output.replica,
        node: output.node,
        index: output.index,
        result: output.result,
        image: decodeImage(output.image),
      }));
      return { run: data.run, commit: data.commit, experiment: data.experiment, outcome: data.outcome, image: decodeImage(data.image), outputs };
    },
  });
}
