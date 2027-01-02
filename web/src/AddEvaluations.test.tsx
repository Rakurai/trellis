import { expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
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

const view = (change: Change, act = vi.fn().mockResolvedValue(undefined), current = tab, idle = true, project = state) => {
  render(
    <AddEvaluations
      state={project}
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

const discardPayload = (request_id: string | null, run: string | null) => ({
  tab: "a",
  change: "C",
  request_id,
  run,
});
const withRun = (interrupted: boolean): Change => ({
  ...withEvaluation({ pending: { count: 1, rubric: proposed, run: "r1" }, subjects: [] }),
  runs: [
    {
      id: "r1",
      interrupted,
      adapter: base.adapter,
      accepted_at: base.accepted_at,
      phase: "rendering",
      origin: "execute",
      change: base.id,
      requested: 1,
      samples: [],
      outputs: [],
      queued: false,
      counts: { requested: 1, completed: 0, failed: 0, unfinished: 1, outputs: 0, missing_outputs: 0 },
    },
  ],
});

it("discards a refused first execution on a stale workflow and shows a server refusal", async () => {
  const refuse = vi.fn().mockRejectedValue(new Error("Evidence changed."));
  view(withEvaluation({ subjects: [], pending: { request_id: "q1", count: 2, rubric: proposed } }), refuse, {
    ...tab,
    tip: "D",
  });
  fireEvent.click(screen.getByRole("button", { name: "Discard evaluation request" }));
  expect(refuse).toHaveBeenCalledWith("discard_evaluations", discardPayload("q1", null));
  expect(await screen.findByText("Evidence changed.")).toBeVisible();
});

it("restores ordinary rendering from an interrupted run", () => {
  const act = view(withRun(true), undefined, tab, false);
  expect(screen.getByText(/interrupted.*ordinary rendering/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Discard evaluation request" }));
  expect(act).toHaveBeenCalledWith("discard_evaluations", discardPayload(null, "r1"));
});

it("offers no discard while the pending run is not confirmed interrupted", () => {
  view(withRun(false));
  expect(screen.queryByRole("button", { name: "Discard evaluation request" })).toBeNull();
});

it("waits for startup and submits one draw for a fixed workflow while retained evaluation stays available", () => {
  const change = {
    ...withEvaluation({ subjects: [], pending: { count: 3, rubric: proposed } }),
    adapter: { name: "comfy-opt", revision: "1" },
    effective_controls: { randomness: [] },
  };
  const starting: StudioState = { ...state, comfyui: { status: "starting", message: null, url: "" } };
  const requests = vi.fn().mockResolvedValue(undefined);
  view(change, requests, tab, true, starting);
  fireEvent.click(screen.getByRole("button", { name: "Retry first execution" }));
  expect(requests).not.toHaveBeenCalled();
  cleanup();
  view(withEvaluation({ subjects, pending: { count: 3, rubric: proposed } }), requests, tab, true, starting);
  fireEvent.click(screen.getByRole("button", { name: "Evaluate additions" }));
  expect(requests).toHaveBeenCalledWith("add_evaluations", { tab: "a", change: "C", rubric: proposed, subjects });
  cleanup();
  const ready = view(change);
  fireEvent.click(screen.getByRole("button", { name: "Retry first execution" }));
  expect(ready).toHaveBeenCalledWith("add_evaluations", expect.objectContaining({ count: 1, subjects: [] }));
});
