import { renderProject as render } from "./renderProject";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act as flush, fireEvent, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { DraftEditor, SAVE_DELAY } from "./DraftEditor";
import { stringifyExact } from "./numbers";
import { type Schema, type Json, type StudioState, type Tab, getScalars } from "./studio";

vi.mock("./studio", async (original) => ({
  ...(await original<typeof import("./studio")>()),
  upload: vi.fn(),
  getScalars: vi.fn(),
}));

const FIELDS: Schema["ScalarFields"] = {
  warning: "Two nodes are not installed.",
  fields: [
    {
      node: "3",
      class_type: "KSampler",
      field: "steps",
      path: "/3/inputs/steps",
      value: 20,
      type: "integer",
      min: 1,
      max: 100,
    },
    { node: "3", class_type: "KSampler", field: "seed", path: "/3/inputs/seed", value: 5, type: "integer" },
    {
      node: "3",
      class_type: "KSampler",
      field: "sampler_name",
      path: "/3/inputs/sampler_name",
      value: "euler",
      type: "text",
      choices: ["euler", "ddim"],
    },
    { node: "3", class_type: "KSampler", field: "cfg", path: "/3/inputs/cfg", value: 7, type: "number" },
  ],
};

const parentChange = (extra: Json = {}) => ({
  id: "c1",
  artifact: "wf.json",
  summary: "Red kite",
  rubric: { questions: [{ id: "q1" }], summaries: [] },
  ...extra,
});
const stateOf = (change: Json = parentChange()) =>
  ({
    changes: [change],
    description: { measurements: [], methods: [] },
    limits: {},
    project: { path: "/p" },
  }) as unknown as StudioState;
const draftOf = (extra: Json = {}): Json => ({
  draft_id: "d1",
  revision: 1,
  source: { kind: "edits", edits: [] },
  parent: "c1",
  references: [],
  context: "",
  summary: "",
  inputs: {},
  controls: { randomness: [], frozen: [] },
  execution: null,
  rubric: { questions: [], summaries: [] },
  review: null,
  ...extra,
});

const setup = (draft: Json, options: { state?: StudioState; tab?: Json } = {}) => {
  const act = vi.fn(async () => {});
  const saved: Json[] = [];
  const saveDraft = vi.fn(async (_tab: string, next: Json) => {
    saved.push(next);
    return { draft_id: String(next.draft_id), revision: Number(next.revision) + 1 };
  });
  const tab = {
    id: "t1",
    title: "T",
    tip: null,
    pending: null,
    draft,
    replying: false,
    ...options.tab,
  } as unknown as Tab;
  const { unmount } = render(
    <QueryClientProvider client={new QueryClient()}>
      <DraftEditor state={options.state ?? stateOf()} act={act} busy={false} saveDraft={saveDraft} tab={tab} />
    </QueryClientProvider>,
  );
  return { act, saved, unmount };
};

const tick = () => flush(async () => void (await vi.advanceTimersByTimeAsync(0)));
const settleTimers = () => flush(async () => void (await vi.advanceTimersByTimeAsync(SAVE_DELAY)));
const openFields = async () => {
  const details = screen.getByText("Edit installed fields").closest("details");
  if (!details) throw new Error("The fields panel is missing.");
  details.open = true;
  fireEvent(details, new Event("toggle"));
  await tick();
  await tick();
};
const field = (name: string) => within(screen.getByRole("group", { name: new RegExp(name) }));
const patch = () => screen.getByRole("textbox", { name: "JSON Patch" });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  vi.mocked(getScalars).mockResolvedValue(FIELDS);
});
afterEach(() => {
  vi.useRealTimers();
  vi.mocked(getScalars).mockReset();
});

it("shows the failed parent’s request and run cause for Fix this, keeping Retry distinct", () => {
  const instruction = "Add a red kite";
  const state = stateOf(parentChange({
    outcome: "failed",
    submission: { source: { instruction } },
    diagnostics: [{ run: "r1" }],
    runs: [{ id: "r1", diagnostics: [{ message: "Missing image", details: { path: "kite.png" } }] }],
  }));
  const repair = draftOf({ source: { kind: "instruction", instruction: "" } });
  const retry = draftOf({ parent: null, retry_of: "c1", source: { kind: "instruction", instruction } });
  for (const draft of [repair, retry]) {
    const { unmount } = setup(draft, { state });
    const field = screen.getByRole("textbox", { name: "Instruction" });
    if (draft === repair) {
      expect(field).toHaveValue("");
      expect(screen.getByText("From Red kite")).toBeVisible();
      expect(screen.getByText("Intended edit: Add a red kite")).toBeVisible();
      expect(screen.getByText(/Missing image$/)).toBeVisible();
      expect(screen.getByText(/kite.png/)).not.toBeVisible();
      fireEvent.click(screen.getByText("Repair details"));
      expect(screen.getByText(/kite.png/)).toBeVisible();
    } else {
      expect(field).toHaveValue(instruction);
      expect(screen.getByText("Retry of c1")).toBeVisible();
      expect(screen.queryByText("Repair details")).toBeNull();
    }
    unmount();
  }
});

it("reads installed fields on demand and saves a typed replacement as an ordinary patch", async () => {
  const { saved } = setup(draftOf());
  await tick();
  expect(getScalars).not.toHaveBeenCalled();
  await openFields();
  expect(getScalars).toHaveBeenCalledWith("/p", "c1", expect.any(AbortSignal));
  expect(screen.getByText("Two nodes are not installed.")).toBeInTheDocument();
  expect(field("steps").getByText("Now 20")).toBeInTheDocument();
  fireEvent.change(field("steps").getByRole("textbox", { name: "New steps" }), { target: { value: "30" } });
  expect(field("steps").getByText("Proposed 30 (now 20)")).toBeInTheDocument();
  await settleTimers();
  expect(saved.at(-1)?.source).toEqual({
    kind: "edits",
    edits: [{ op: "replace", path: "/3/inputs/steps", value: 30 }],
  });
  expect(patch()).toHaveValue(stringifyExact([{ op: "replace", path: "/3/inputs/steps", value: 30 }], 2));
});

it("keeps a seed above 2^53 exact, accepts 7.0 as the unchanged 7 and refuses values outside the bounds", async () => {
  const { saved } = setup(draftOf());
  await openFields();
  fireEvent.change(field("seed").getByRole("textbox", { name: "New seed" }), {
    target: { value: "18446744073709551615" },
  });
  fireEvent.change(field("cfg").getByRole("textbox", { name: "New cfg" }), { target: { value: "7.0" } });
  fireEvent.change(field("steps").getByRole("textbox", { name: "New steps" }), { target: { value: "500" } });
  expect(field("steps").getByText("From 1 to 100.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve & build" })).toBeDisabled();
  await settleTimers();
  expect(stringifyExact(saved.at(-1)?.source)).toBe(
    '{"kind":"edits","edits":[{"op":"replace","path":"/3/inputs/seed","value":18446744073709551615}]}',
  );
});

it("proposes a choice as text and removes the operation when the existing value returns", async () => {
  const { saved } = setup(
    draftOf({ source: { kind: "edits", edits: [{ op: "replace", path: "/3/inputs/steps", value: 31 }] } }),
  );
  await openFields();
  fireEvent.mouseDown(field("sampler_name").getByRole("combobox", { name: "New sampler_name" }));
  fireEvent.click(screen.getByRole("option", { name: "ddim" }));
  await settleTimers();
  expect(saved.at(-1)?.source).toEqual({
    kind: "edits",
    edits: [
      { op: "replace", path: "/3/inputs/steps", value: 31 },
      { op: "replace", path: "/3/inputs/sampler_name", value: "ddim" },
    ],
  });
  fireEvent.click(field("sampler_name").getByRole("button", { name: "Revert" }));
  await settleTimers();
  expect(saved.at(-1)?.source).toEqual({
    kind: "edits",
    edits: [{ op: "replace", path: "/3/inputs/steps", value: 31 }],
  });
});

it("retries an unavailable field read only on request", async () => {
  vi.mocked(getScalars).mockRejectedValueOnce(new Error("Loam is not running."));
  setup(draftOf());
  await openFields();
  await flush(async () => void (await vi.advanceTimersByTimeAsync(10_000)));
  expect(getScalars).toHaveBeenCalledTimes(1);
  expect(screen.getByText(/Loam is not running/)).toBeInTheDocument();
  fireEvent.click(within(screen.getByRole("region", { name: "Exact values" })).getByRole("button", { name: "Retry" }));
  await tick();
  await tick();
  expect(getScalars).toHaveBeenCalledTimes(2);
  expect(screen.getByText("Now 20")).toBeInTheDocument();
});

const lockOf = (extra: Json = {}) => ({
  sample: "s1",
  run: "r1",
  output: "o1",
  path: "out/red.png",
  inputs: { photo: { location: "project", path: "locked.png" } },
  controls: { randomness: [{ path: "/3/inputs/seed", policy: "fixed", start: "18446744073709551615" }], frozen: [] },
  prior_inputs: { photo: { location: "project", path: "before.png" } },
  prior_overrides: { mask: { location: "project", path: "m0.png" } },
  prior_controls: { randomness: [{ path: "/3/inputs/seed", policy: "random", start: "0" }], frozen: [] },
  prior_count: 4,
  ...extra,
});
const lockedDraft = () =>
  draftOf({
    source: { kind: "instruction", instruction: "" },
    lock: lockOf(),
    inputs: { photo: { location: "project", path: "locked.png" } },
    controls: lockOf().controls,
    execution: { count: 1, inputs: {}, scoring: "original" },
  });

it("shows the locked sample and restores inputs and randomness independently while the lock stays", async () => {
  const { saved } = setup(lockedDraft());
  const panel = within(screen.getByRole("region", { name: "Locked sample" }));
  expect(panel.getByRole("img")).toHaveAttribute("src", expect.stringContaining("out%2Fred.png"));
  expect(panel.getAllByText("As locked")).toHaveLength(2);
  fireEvent.click(panel.getByRole("button", { name: "Restore earlier inputs" }));
  await settleTimers();
  expect(saved.at(-1)).toMatchObject({
    inputs: lockOf().prior_inputs,
    controls: lockOf().controls,
    execution: { count: 1, inputs: lockOf().prior_overrides },
    lock: lockOf(),
  });
  expect(panel.getAllByText("Changed since lock")).toHaveLength(1);
  fireEvent.click(panel.getByRole("button", { name: "Restore earlier seeds and samples" }));
  await settleTimers();
  expect(saved.at(-1)).toMatchObject({
    inputs: lockOf().prior_inputs,
    controls: lockOf().prior_controls,
    execution: { count: 4, inputs: lockOf().prior_overrides },
  });
});

it("runs one draw when every source is fixed and explains how to vary", async () => {
  const { saved } = setup({ ...lockedDraft(), execution: { count: 3, inputs: {}, scoring: "original" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "x" } });
  await settleTimers();
  expect(saved.at(-1)?.execution).toMatchObject({ count: 1 });
  expect(screen.getByRole("spinbutton", { name: "Samples" })).toBeDisabled();
  expect(screen.getByText(/set a seed to random or increment/)).toBeInTheDocument();
});

it("protects inherited criteria and moves the saved draft to a new branch only after saving", async () => {
  const { act } = setup(draftOf(), { tab: { basis: "c0" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Summary" }), { target: { value: "x" } });
  fireEvent.click(screen.getByRole("button", { name: "New branch from here" }));
  await settleTimers();
  await tick();
  expect(act).toHaveBeenCalledWith("fork_draft", { tab: "t1", draft_id: "d1", revision: 2 });
});

it("offers no branch when a retry restores the submitted request", () => {
  setup(draftOf({ retry_of: "failed" }));
  expect(screen.queryByRole("button", { name: "New branch from here" })).toBeNull();
});

it("offers no branch for an empty explicit split", () => {
  setup(draftOf(), { tab: { basis: "c1", external: false, entries: [] } });
  expect(screen.queryByRole("button", { name: "New branch from here" })).toBeNull();
});

it("reviews basis, changes, samples, scoring, invalid fields and evaluation warnings beside approval", () => {
  const state = stateOf(
    parentChange({
      evaluation: {
        effective: { questions: [], summaries: [] },
        observations: [],
        subjects: [],
        warning: "Parent scores are unavailable.",
      },
    }),
  );
  setup(
    draftOf({
      source: { kind: "edits", edits: [{ op: "remove", path: "/1" }] },
      controls: { randomness: [{ path: "/3/inputs/seed", policy: "random", start: 0 }] },
      execution: { count: 3, inputs: {}, scoring: "original" },
    }),
    { state },
  );
  const review = screen.getByLabelText("Review before approval");
  expect(review).toHaveTextContent("Review details · 1 warning");
  const details = review as HTMLDetailsElement;
  details.open = true;
  fireEvent(details, new Event("toggle"));
  expect(within(review).getByText(/"op":"remove"/)).toBeInTheDocument();
  expect(within(review).getByText("Parent scores are unavailable.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve & run 3 samples" })).toBeDisabled();
});

it("preserves ordered expert edits when a scalar path is tested", async () => {
  const edits = [
    { op: "test", path: "/3/inputs/steps", value: 20 },
    { op: "replace", path: "/3/inputs/steps", value: 23 },
  ];
  setup(draftOf({ source: { kind: "edits", edits } }));
  await openFields();
  expect(screen.getByText(/preserve the order/)).toBeVisible();
  expect(patch()).toHaveValue(stringifyExact(edits, 2));
});

it("jumps from review to an empty instruction without submitting", () => {
  const { act } = setup(draftOf({ source: { kind: "instruction", instruction: "" } }), {
    state: stateOf(parentChange({ rubric: { questions: [], summaries: [] } })),
  });
  const review = screen.getByLabelText("Review before approval");
  if (!(review instanceof HTMLDetailsElement)) throw Error("Review is unavailable");
  review.open = true;
  fireEvent(review, new Event("toggle"));
  fireEvent.click(within(review).getByRole("button", { name: "Go to field" }));
  expect(screen.getByRole("textbox", { name: "Instruction" })).toHaveFocus();
  expect(act).not.toHaveBeenCalled();
});

it("includes inherited checks in the saved draft and waits for explicit approval", async () => {
  const { act, saved } = setup(draftOf({source:{kind:"instruction", instruction:"Adjust light"}}));
  fireEvent.click(screen.getByRole("button", {name:"Include additions"}));
  await settleTimers();
  expect(act).not.toHaveBeenCalled();
  expect(saved.at(-1)?.rubric).toEqual(parentChange().rubric);
  fireEvent.click(screen.getByRole("button", {name:/Approve/}));
  await tick();
  expect(act).toHaveBeenCalledWith("submit", {tab:"t1", draft:expect.objectContaining({rubric:parentChange().rubric})});
});
