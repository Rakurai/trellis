import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

type RunRecord = components["schemas"]["RunView"];
type ExperimentRecord = components["schemas"]["ExperimentView"];
type BaselineRecord = components["schemas"]["BaselineView"];
type OutputRecord = components["schemas"]["ExperimentOutput"];

/**
 * How a run began, in the wire's three cases. A measured start carries the producer's primary measure, which may itself be
 * absent from the record; an unmeasured start measured nothing; a run may record no start at all. The cases never read as one another.
 */
export type RunBaseline =
  | { kind: "measured"; commit: string; metric: string | null; value: number | null }
  | { kind: "unmeasured_start"; commit: string }
  | { kind: "not_recorded" };

export type RunThread = { id: string; branch: string; baseline: RunBaseline; experiments: RunRecord["experiments"] };

/** Whether the record is an abandoned one and, if so, the reason it states. Separate from whether its media are present. */
export type Abandonment = { kind: "abandoned"; reason: string | null } | { kind: "not_abandoned" };

/** What the experiment page shows in the image's place. Available and unavailable stay distinct; the words are the studio's. */
export type RetainedImage = { kind: "available"; url: string } | { kind: "unavailable"; reason: string; words: string };

/** What the manifest records for one output slot, as stated and apart from whether its image can be shown. */
export type OutputEvidence = components["schemas"]["OutputEvidence"];

/** One output slot of the experiment, as the producer identified it. Its image is its own and never a neighbor's. */
export type RetainedOutput = { replica: number; node: string; index: number; result: string; image: RetainedImage; evidence: OutputEvidence };

/** What the record's manifest states about the whole result. */
export type RecordedManifest = components["schemas"]["RecordedManifest"];

export type ExperimentPage = {
  run: ExperimentRecord["run"];
  commit: string;
  experiment: string;
  /** The producer's own label, as recorded. */
  outcome: string;
  abandonment: Abandonment;
  /** The record's full commit text as stored. */
  message: string;
  /** The manifest's failure and prose, or null when its output location is not readable. */
  manifest: RecordedManifest | null;
  image: RetainedImage;
  /** Every slot in the wire's order; empty where the studio sent none. */
  outputs: RetainedOutput[];
};

/** A run's measured baseline in the shape of an experiment page, with the same image and output-slot cases. */
export type BaselinePage = {
  run: BaselineRecord["run"];
  commit: string;
  metric: string | null;
  value: number | null;
  image: RetainedImage;
  outputs: RetainedOutput[];
};

/** The baseline address either holds a baseline or the studio says why it holds none. A failed read is an error, not either. */
export type BaselineResult = { kind: "found"; page: BaselinePage } | { kind: "missing"; words: string };

/** Every query about an external target's recorded runs starts with this. */
export const runsKey = ["runs"] as const;
export const runListKey = [...runsKey, "list"] as const;
export const experimentKey = (runId: string, commit: string) => [...runsKey, runId, commit] as const;
export const baselineKey = (runId: string) => [...runsKey, runId, "baseline"] as const;

/** The one place the wire's image union becomes the view model's. */
function decodeImage(image: ExperimentRecord["image"]): RetainedImage {
  return image.status === "available" ? { kind: "available", url: image.url } : { kind: "unavailable", reason: image.reason, words: image.message };
}

function decodeBaseline(baseline: RunRecord["baseline"]): RunBaseline {
  switch (baseline.status) {
    case "measured":
      return { kind: "measured", commit: baseline.commit, metric: baseline.primary_metric, value: baseline.primary_value };
    case "unmeasured_start":
      return { kind: "unmeasured_start", commit: baseline.commit };
    case "not_recorded":
      return { kind: "not_recorded" };
  }
}

function decodeOutputs(outputs: OutputRecord[] | undefined): RetainedOutput[] {
  return (outputs ?? []).map((output) => ({
    replica: output.replica,
    node: output.node,
    index: output.index,
    result: output.result,
    image: decodeImage(output.image),
    evidence: output.evidence,
  }));
}

/** The target's run threads in the studio's order. A failed read throws the studio's words and never reads as an empty project. */
export function useRunList() {
  const api = useApi();
  return useQuery({
    queryKey: runListKey,
    queryFn: async (): Promise<RunThread[]> => {
      const { data, error } = await api.GET("/api/project/runs");
      if (error || !data) throw new Error(failureMessage(error, "The runs did not load."));
      return data.runs.map((run) => ({ id: run.id, branch: run.branch, baseline: decodeBaseline(run.baseline), experiments: run.experiments }));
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
      const abandonment: Abandonment = data.abandonment ? { kind: "abandoned", reason: data.abandonment.reason } : { kind: "not_abandoned" };
      return {
        run: data.run,
        commit: data.commit,
        experiment: data.experiment,
        outcome: data.outcome,
        abandonment,
        message: data.message,
        manifest: data.manifest,
        image: decodeImage(data.image),
        outputs: decodeOutputs(data.outputs),
      };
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
      if (data) {
        const page: BaselinePage = {
          run: data.run,
          commit: data.commit,
          metric: data.primary_metric,
          value: data.primary_value,
          image: decodeImage(data.image),
          outputs: decodeOutputs(data.outputs),
        };
        return { kind: "found", page };
      }
      if (typeof error === "object" && error !== null && "error" in error && error.error.kind === "baseline_not_found") {
        return { kind: "missing", words: failureMessage(error, "This run records no baseline.") };
      }
      throw new Error(failureMessage(error, "The baseline did not load."));
    },
  });
}
