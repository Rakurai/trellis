import { expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { AddEvaluations } from "./AddEvaluations";
import type { Change, Schema, StudioState, Tab } from "./studio";

const question = (id: string): Schema["DraftQuestion"] => ({
  id,
  text: id,
  scope: "sample",
  type: "boolean",
  method: "judge",
});
const effective: Schema["DraftRubric"] = { questions: [question("q1")], summaries: [] };
const proposed: Schema["DraftRubric"] = { questions: [question("q1"), question("q2")], summaries: [] };
const subjects: Schema["Subject"][] = [{ kind: "sample", id: "s1" }];

const base = {
  id: "C",
  summary: "New light",
  parent: "B",
  references: [],
  submission: { kind: "instruction", context: "" },
  eligible: true,
  artifact: "w.json",
  artifact_present: true,
  interrupted: false,
  queued: false,
  outcome: "completed",
  adapter: { name: "demo", revision: "1" },
  accepted_at: "2026-01-01T00:00:00Z",
  phase: "done",
  runs: [],
  observations: [{ id: "o9" }, { id: "o8", source_run: "r" }],
  combined: [],
} as unknown as Change;
const withEvaluation = (evaluation: Partial<Schema["Evaluation"]>): Change => ({
  ...base,
  evaluation: { effective, observations: ["o1"], subjects, ...evaluation },
});
const state = { project: { path: "/p" }, description: {}, changes: [] } as unknown as StudioState;
const tab = { id: "a", title: "Morning", tip: "C" } as unknown as Tab;

const view = (change: Change, act = vi.fn().mockResolvedValue(undefined), current = tab, idle = true) => {
  render(
    <AddEvaluations
      state={state}
      act={act}
      busy={false}
      saveDraft={vi.fn()}
      change={change}
      tab={current}
      parent={undefined}
      idle={idle}
      branch={vi.fn()}
    />,
  );
  return act;
};

it("keeps a failed first execution for retry with its count and proposed additions", () => {
  const act = view(withEvaluation({ subjects: [], pending: { count: 3, rubric: proposed } }));
  expect(screen.getByLabelText("Samples to render")).toHaveValue(3);
  fireEvent.click(screen.getByRole("button", { name: "Retry first execution" }));
  expect(act).toHaveBeenCalledWith("add_evaluations", {
    tab: "a",
    change: "C",
    rubric: proposed,
    subjects: [],
    count: 3,
  });
});

it("lists approved extensions apart from independent observations", () => {
  view(withEvaluation({}));
  expect(screen.getByText("Approved extensions: o1")).toBeVisible();
  expect(screen.getByText(/Independent observations.*o9/)).toBeVisible();
  expect(screen.queryByText(/Independent observations.*o8/)).toBeNull();
  expect(screen.getByText(/Parent comparison unavailable/)).toBeVisible();
});
