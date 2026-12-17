import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { runsKey } from "./runQueries";

type ComparisonRecord = components["schemas"]["ComparisonView"];

/** What kind of record a base is. A run's start that was never measured is a base too, and holds no image. */
export type BaseRecordKind = "experiment" | "baseline" | "start";

/**
 * The comparison base in the wire's three cases. An automatic base states its basis (recorded by the record, or derived from the
 * run's history); a chosen one states none. An unavailable base keeps its own reason and never reads as an empty change list.
 */
export type ComparisonBase =
  | { kind: "measured_parent"; run: { id: string; branch: string }; commit: string; experiment: string | null; record: BaseRecordKind; basis: "recorded" | "derived" }
  | { kind: "selected"; run: { id: string; branch: string }; commit: string; experiment: string | null; record: BaseRecordKind }
  | { kind: "unavailable"; reason: "no_measured_parent" | "unresolved_parent" };

/** One edit to a workflow source input. `before` and `after` are JSON text, or null where the input did not exist on that side. */
export type WorkflowEdit = { node: string; classType: string | null; input: string; change: "added" | "changed" | "removed"; before: string | null; after: string | null };

/** An empty list of edits is a real result, apart from the reasons no list could be made. */
export type ComparisonEdits = { kind: "available"; changes: WorkflowEdit[] } | { kind: "unavailable"; reason: "base_missing" | "source_missing" | "source_unreadable" };

/** The unified diff text as the repository states it. It is text to show, never markup. */
export type ComparisonDiff = { kind: "available"; text: string } | { kind: "unavailable"; reason: "base_missing" | "diff_too_large" };

/** One side of a measure. A measured zero stays a value; a side that was not measured keeps the measure's name and says so. */
export type MeasureSide = { kind: "measured"; value: number } | { kind: "unavailable" };

export type ComparedMeasure = { name: string; selected: MeasureSide; base: MeasureSide };

export type CheckStatus = "passed" | "failed" | "unverified";

export type ComparisonPage = {
  selected: { commit: string; experiment: string };
  base: ComparisonBase;
  edits: ComparisonEdits;
  diff: ComparisonDiff;
  measures: ComparedMeasure[];
  checks: { name: string; status: CheckStatus }[];
  evidenceRef: string | null;
};

/** The comparison of one experiment, keyed by run, commit and base; an automatic base has its own key. */
export const comparisonKey = (runId: string, commit: string, base: string | null) => [...runsKey, runId, commit, "comparison", base ?? "measured-parent"] as const;

function decodeBase(base: ComparisonRecord["base"]): ComparisonBase {
  switch (base.status) {
    case "measured_parent":
      return { kind: "measured_parent", run: base.run, commit: base.commit, experiment: base.experiment, record: base.kind, basis: base.basis };
    case "selected":
      return { kind: "selected", run: base.run, commit: base.commit, experiment: base.experiment, record: base.kind };
    case "unavailable":
      return { kind: "unavailable", reason: base.reason };
  }
}

const json = (value: unknown): string => JSON.stringify(value) ?? "null";

function decodeEdits(edits: ComparisonRecord["edits"]): ComparisonEdits {
  if (edits.status === "unavailable") return { kind: "unavailable", reason: edits.reason };
  return {
    kind: "available",
    changes: edits.changes.map((edit) => ({
      node: edit.node,
      classType: edit.class_type,
      input: edit.input,
      change: edit.change,
      before: edit.change === "added" ? null : json(edit.before),
      after: edit.change === "removed" ? null : json(edit.after),
    })),
  };
}

function decodeSide(side: ComparisonRecord["measures"][number]["selected"]): MeasureSide {
  return side.status === "measured" ? { kind: "measured", value: side.value } : { kind: "unavailable" };
}

/** The one place the comparison's wire unions become the view model's. */
export function decodeComparison(data: ComparisonRecord): ComparisonPage {
  return {
    selected: data.selected,
    base: decodeBase(data.base),
    edits: decodeEdits(data.edits),
    diff: data.diff.status === "available" ? { kind: "available", text: data.diff.text } : { kind: "unavailable", reason: data.diff.reason },
    measures: data.measures.map((measure) => ({ name: measure.name, selected: decodeSide(measure.selected), base: decodeSide(measure.base) })),
    checks: data.checks,
    evidenceRef: data.evidence_ref,
  };
}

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
      return decodeComparison(data);
    },
  });
}
