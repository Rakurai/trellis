import { renderProject as render } from "./renderProject";
import { expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ExplorationCard } from "./Experiments";
import type { Change, Schema, StudioState, Tab } from "./studio";

const rubric: Schema["Rubric"] = {
  questions: [{ id: "q1", text: "Sky is warm", type: "number", scope: "sample", method: "judge" }],
  summaries: [{ id: "warmth", question: "q1", operation: "median" }],
};
const evidence = {
  question: null,
  summary: rubric.summaries?.[0],
  value: 0.5,
  total: 23,
  available: 17,
  missing: 6,
} as Schema["Evidence"];
const assessment = (at: string, lesson: string): Schema["Assessment"] => ({
  at,
  lesson,
  reason: "",
  rationale: "",
  evidence: [evidence],
});

const change = (id: string, path = "workflow.json"): Change => ({
  id,
  parent: null,
  runs: [],
  observations: [],
  combined: [],
  eligible: true,
  outcome: "completed",
  rubric: { questions: [], summaries: [] },
  submission: { kind: "instruction", context: "" },
  artifact_present: true,
  queued: false,
  interrupted: false,
  references: [],
  adapter: { name: "example", revision: "1" },
  phase: "ready",
  accepted_at: "t",
  effective_controls: {},
  diff: [{ action: "modify", path }],
});

const trials: Schema["Try"][] = [
  {
    number: 2,
    started_at: "t",
    prescription: "Cool the sky",
    reason: "",
    change: null,
    outcome: "refused",
    diagnostics: [{ field: "controls.sky", message: "outside bounds" }],
  },
  {
    number: 1,
    started_at: "t",
    prescription: "Warm the sky",
    reason: "Sunsets read warm",
    change: "c1",
    outcome: "completed",
    lesson: "Warmth helped",
    assessments: [assessment("2026-02-01", "Later view"), assessment("2026-01-01", "Early view")],
  },
  { number: 3, started_at: "t", prescription: "Wider crop", reason: "", change: "c3" },
];

function setup({
  ended = true,
  optimus = true,
  report = true,
  active,
  live,
}: { ended?: boolean; optimus?: boolean; report?: boolean; active?: string[]; live?: Schema["OptimusActivity"] } = {}) {
  const act = vi.fn().mockResolvedValue(undefined);
  const tab: Tab = { external: false, id: "t1", title: "T", tip: "c1", pending: null, draft: null, replying: false };
  const record: Schema["Report"] = {
    id: "r1",
    phase: "ready",
    accepted_at: "t",
    ended_at: ended ? "t" : null,
    active,
    tries: trials,
    mandate: {
      goal: "warmer",
      scope: "sky",
      context: "",
      max_tries: 3,
      samples: 1,
      rubric,
      objective: { summary_id: "warmth", sense: "maximize" },
    },
  };
  const state: StudioState = {
    project: null,
    suggested_directory: "",
    adapters: [],
    description: { measurements: [] },
    limits: {},
    service: true,
    agent: true,
    errors: [],
    tabs: [tab],
    active: "t1",
    activity: [],
    workspaces: [],
    changes: [change("c1"), change("c3", "crop.json")],
    optimus: {
      description: optimus ? { defaults: {} } : null,
      list: [],
      records: report ? [record] : [],
      activity: live ? [live] : [],
      dismissed: [],
      stale: false,
      error: null,
    },
  };
  const group: Schema["ExplorationGroup"] = {
    finished: true,
    search: "r1",
    start: "c0",
    adopted: null,
    dismissed: false,
    follow_up: null,
    tries: [
      { number: 1, change: "c1", linked: false },
      { number: 3, change: "c3", linked: false },
    ],
  };
  render(
    <ExplorationCard
      saveDraft={vi.fn()}
      state={state}
      act={act}
      busy={false}
      tab={tab}
      group={group}
      onJump={vi.fn()}
    />,
  );
  return userEvent.setup();
}

it("orders a refused attempt among the others and reads its diagnostic, proposal and absent change", () => {
  setup();
  const order = screen.getAllByText(/^Try \d$/).map((each) => each.textContent);
  expect(order).toEqual(["Try 1", "Try 2", "Try 3"]);
  const refused = screen.getByRole("region", { name: "Try 2" });
  expect(within(refused).getByText("refused")).toBeInTheDocument();
  expect(within(refused).getByText(/controls\.sky.*outside bounds/)).toBeInTheDocument();
  expect(within(refused).getByText("Proposal: Cool the sky")).toBeInTheDocument();
  expect(within(refused).getByText("Actual change: none")).toBeInTheDocument();
});

it("keeps the original lesson beside reassessments in date order with named metrics and coverage", () => {
  setup();
  expect(screen.getByText("Original lesson: Warmth helped")).toBeInTheDocument();
  const sections = screen.getAllByRole("region", { name: /Original assessment|Reassessment/ });
  expect(sections.map((each) => each.getAttribute("aria-label"))).toEqual([
    "Original assessment 2026-01-01",
    "Reassessment 2026-02-01",
  ]);
  const original = sections[0]!;
  expect(original).toHaveTextContent(/median.*Sky is warm/i);
  expect(original).toHaveTextContent(/\b0\.5\b/);
  expect(original).toHaveTextContent(/\b17\s*(?:\/|of)\s*23\s*answer/i);
  expect(original).toHaveTextContent(/\b6\s*missing/i);
  expect(screen.getByText("Actual change: modify workflow.json")).toBeInTheDocument();
  expect(screen.getByText(/maximize.*median.*Sky is warm/i)).toBeInTheDocument();
});

it("does not call an unfinished try underway unless the live search says so", () => {
  setup({ ended: false });
  expect(screen.getByText("Status unknown")).toBeInTheDocument();
  expect(screen.queryByText("Underway")).toBeNull();
  expect(screen.getByText("Pending work is unknown.")).toBeInTheDocument();
});

it("shows underway for the live try and its pending identifiers", () => {
  setup({ ended: false, live: { id: "r1", state: "running", phase: "waiting", try_number: 3, active: ["run-9"] } });
  expect(screen.getByText("Underway")).toBeInTheDocument();
  expect(screen.getByText("Pending work: run-9")).toBeInTheDocument();
});

it("keeps the attempts visible with detail unavailable when the report cannot be read", () => {
  setup({ report: false, optimus: false });
  expect(screen.getByText(/Report detail is unavailable/)).toBeInTheDocument();
  expect(screen.getAllByText(/^Try \d$/).map((each) => each.textContent)).toEqual(["Try 1", "Try 3"]);
  expect(screen.queryByRole("button", { name: "New exploration from these settings" })).toBeNull();
});

it("offers a new exploration from a closed report only while Optimus is available", async () => {
  const user = setup();
  await user.click(screen.getByRole("button", { name: "New exploration from these settings" }));
  expect(screen.getByRole("button", { name: "Start exploration" })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("button", { name: "Start exploration" })).toBeNull();
});

it("offers no new exploration from a report that is still open", () => {
  setup({ ended: false });
  expect(screen.queryByRole("button", { name: "New exploration from these settings" })).toBeNull();
});
