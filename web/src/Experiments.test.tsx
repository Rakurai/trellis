import { renderProject as render } from "./renderProject";
import { expect, it, vi } from "vitest";
import { act as flush, cleanup, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ExplorationCard, Experiments } from "./Experiments";
import { type Schema, type Change, type Json, type StudioState, type Tab, type Upload, upload } from "./studio";

vi.mock("./studio", async (original) => ({ ...(await original<typeof import("./studio")>()), upload: vi.fn() }));

const change = (id: string, question: string): Change => ({
  id,
  parent: null,
  runs: [],
  observations: [],
  combined: [],
  eligible: true,
  rubric: {
    questions: [{ id: question, text: question, type: "boolean", scope: "sample", method: "judge" }],
    summaries: [],
  },
  submission: { kind: "instruction", context: "" },
  artifact_present: true,
  queued: false,
  interrupted: false,
  references: [],
  adapter: { name: "example", revision: "1" },
  phase: "ready",
  accepted_at: "t",
  effective_controls: {},
});
const report = (id: string, changeId: string, conditions: Schema["Mandate"]["conditions"]): Schema["Report"] => ({
  id,
  phase: "ready",
  accepted_at: "t",
  ended_at: "t",
  mandate: { context: "", samples: 1, scope: "example", max_tries: 1, goal: `goal ${id}`, conditions },
  tries: [{ number: 1, prescription: "", reason: "", started_at: "t", change: changeId, outcome: "completed" }],
});
const donorCondition = { type: "interpretive", text: "donor condition", reference: null } as const;

function setup(dismissed: string[], optimus: Json = {}) {
  const act = vi.fn().mockResolvedValue(undefined);
  const tab: Tab = {
    external: false,
    id: "t1",
    title: "T",
    tip: "c1",
    basis: "c1",
    pending: null,
    draft: null,
    replying: false,
  };
  const records = [report("r1", "c1", []), report("r2", "c2", [donorCondition]), report("r3", "c3", [])];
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
    changes: [change("c1", "daylight"), change("c2", "contrast"), change("c3", "color")],
    optimus: {
      description: { defaults: {} },
      list: records.map(({ id }) => ({ id, goal: id })),
      records,
      activity: [],
      dismissed,
      stale: false,
      error: null,
      ...optimus,
    },
  };
  render(<Experiments saveDraft={vi.fn()} state={state} act={act} busy={false} tab={tab} />);
  return { act, user: userEvent.setup() };
}

async function choose(user: ReturnType<typeof userEvent.setup>, label: string, option: string) {
  await user.click(screen.getByRole("combobox", { name: label }));
  await user.click(await screen.findByRole("option", { name: new RegExp(option) }));
}

async function openForm(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: "Explore" }));
  await user.type(screen.getByLabelText("Goal"), "g");
  await user.type(screen.getByLabelText("Scope (what may change)"), "s");
}

async function submittedMandate(dismissed: string[]): Promise<Json> {
  const { act, user } = setup(dismissed);
  await openForm(user);
  await choose(user, "Donor", "c2");
  await user.click(screen.getByRole("button", { name: "Use donor" }));
  await user.click(screen.getByRole("button", { name: "Start exploration" }));
  return act.mock.calls[0]?.[1].mandate;
}

it("submits the same donor criteria whether or not the donor report was dismissed", async () => {
  const before = await submittedMandate([]);
  cleanup();
  const after = await submittedMandate(["r2"]);
  expect(before.donor).toBe("c2");
  expect(before.conditions).toEqual([donorCondition]);
  expect(after).toEqual(before);
});

it("shows both recipient and donor checks before resolving criteria", async () => {
  const { user } = setup([]);
  await openForm(user);
  await choose(user, "Donor", "c2");
  const choices = within(screen.getByRole("region", { name: "Resolve criteria" }));
  expect(choices.getByText(/daylight/)).toBeVisible();
  expect(choices.getByText(/contrast/)).toBeVisible();
  expect(choices.getByText("donor condition")).toBeVisible();
});

it("requires a fresh choice when the donor changes", async () => {
  const { act, user } = setup([]);
  await openForm(user);
  await choose(user, "Donor", "c2");
  expect(screen.getByRole("button", { name: "Start exploration" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Use donor" }));
  expect(screen.getByRole("button", { name: "Start exploration" })).toBeEnabled();
  await choose(user, "Donor", "c3");
  expect(screen.getByRole("button", { name: "Start exploration" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Use recipient" }));
  await user.click(screen.getByRole("button", { name: "Start exploration" }));
  const mandate = act.mock.calls[0]?.[1].mandate;
  expect(mandate.donor).toBe("c3");
  expect(mandate.conditions).toEqual([]);
});

const group = (over: Partial<Schema["ExplorationGroup"]> = {}): Schema["ExplorationGroup"] => ({
  finished: true,
  search: "r1",
  start: "c1",
  tries: [
    { number: 1, change: "c2", linked: false },
    { number: 2, change: "c3", linked: false },
  ],
  adopted: null,
  dismissed: false,
  follow_up: null,
  ...over,
});

function card(g: Schema["ExplorationGroup"], optimus: StudioState["optimus"] = null, busy = false) {
  const act = vi.fn().mockResolvedValue(undefined);
  const onJump = vi.fn();
  const tab: Tab = { external: false, id: "t1", title: "T", tip: "c1", pending: null, draft: null, replying: false };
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
    changes: [
      change("c1", "a"),
      { ...change("c2", "b"), outcome: "completed" },
      { ...change("c3", "c"), outcome: "completed" },
    ],
    optimus,
  };
  render(
    <ExplorationCard saveDraft={vi.fn()} state={state} act={act} busy={busy} tab={tab} group={g} onJump={onJump} />,
  );
  return { act, onJump, user: userEvent.setup() };
}

it("lists persisted tries oldest first and adopts under the group's search id without Optimus", async () => {
  const { act, user } = card(group());
  const tries = screen.getAllByRole("article", { name: /^Change / });
  expect(tries[0]).toHaveAccessibleName("Change c2");
  expect(tries[1]).toHaveAccessibleName("Change c3");
  await user.click(screen.getByRole("button", { name: "Adopt try 1" }));
  expect(act).toHaveBeenCalledWith("adopt", { id: "r1", tab: "t1", change: "c2" });
});

it("shows adopted evidence and locates the linked result on its owning branch", async () => {
  const { user, onJump } = card(group({ adopted: "c2", tries: [{ number: 1, change: "c2", linked: true }] }));
  expect(screen.getByRole("article", { name: "Change c2" })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Locate try 1" }));
  expect(onJump).toHaveBeenCalledWith("c2");
});

it("collapses an adopted group to the chosen try and can still locate the others", async () => {
  const { user, onJump } = card(group({ adopted: "c2" }));
  expect(screen.queryByRole("article", { name: "Change c2" })).not.toBeNull();
  expect(screen.queryByRole("article", { name: "Change c3" })).toBeNull();
  expect(screen.queryByRole("button", { name: /Adopt try/ })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Show 2 tries" }));
  await user.click(screen.getByRole("button", { name: "Locate try 2" }));
  expect(onJump).toHaveBeenCalledWith("c3");
});

it("keeps a dismissed group inspectable through its summary and offers no second dismissal", async () => {
  const { user, onJump, act } = card(group({ dismissed: true }));
  expect(screen.queryByRole("article", { name: "Change c2" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
  await user.click(screen.getByRole("button", { name: /Try 1\b.*\bc2\b/ }));
  expect(screen.queryByRole("article", { name: "Change c2" })).not.toBeNull();
  expect(onJump).toHaveBeenCalledWith("c2");
  expect(act).not.toHaveBeenCalled();
});

it("dismisses an undecided ended search under the group's search id", async () => {
  const { act, user } = card(group());
  await user.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(act).toHaveBeenCalledWith("dismiss", { id: "r1", tab: "t1" });
});

it("lets Stop work while another action is busy", async () => {
  const optimus = {
    description: {},
    list: [],
    records: [],
    activity: [{ id: "r1", phase: "waiting", state: "running" }],
    dismissed: [],
    stale: false,
    error: null,
  } as StudioState["optimus"];
  const { act, user } = card(group(), optimus, true);
  await user.click(screen.getByRole("button", { name: "Stop" }));
  expect(act).toHaveBeenCalledWith("stop_search", { id: "r1" });
});

it("shows stale Optimus data with its error beside the launcher", () => {
  setup([], { stale: true, error: "Optimus failed (exit 2, ref ab12cd34)." });
  expect(screen.getByRole("alert")).toHaveTextContent(/last known.*exit 2/);
});

it("blocks continuing a branch that has a draft but allows branching from scratch", async () => {
  const act = vi.fn().mockResolvedValue(undefined);
  const tab: Tab = {
    external: false,
    id: "t1",
    title: "T",
    tip: "c1",
    pending: null,
    draft: { draft_id: "d", revision: 1 } as Tab["draft"],
    replying: false,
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
    changes: [change("c1", "a")],
    optimus: {
      description: { defaults: {} },
      list: [],
      records: [],
      activity: [],
      dismissed: [],
      stale: false,
      error: null,
    },
  };
  render(<Experiments saveDraft={vi.fn()} state={state} act={act} busy={false} tab={tab} />);
  const user = userEvent.setup();
  await openForm(user);
  expect(screen.getByRole("button", { name: "Start exploration" })).toBeDisabled();
  await choose(user, "Start", "From scratch");
  await user.click(screen.getByRole("button", { name: "Start exploration" }));
  expect(act).toHaveBeenCalledWith(
    "explore",
    expect.objectContaining({ tab: "t1", mandate: expect.objectContaining({ start: null }) }),
  );
});

const stored: Upload = {
  name: "n.png",
  path: ".trellis/attachments/1/n.png",
  id: "1",
  media_type: "image/png",
  size: 1,
};

/** Adds an input named img to the construction inputs and starts an upload that the returned function completes. */
async function startUpload(user: ReturnType<typeof userEvent.setup>) {
  let finish: (value: Upload) => void = () => {};
  vi.mocked(upload).mockImplementationOnce(
    () =>
      new Promise<Upload>((resolve) => {
        finish = resolve;
      }),
  );
  const section = screen.getByRole("region", { name: "Construction inputs" });
  await user.type(within(section).getByRole("textbox", { name: "Input name" }), "img");
  await user.click(within(section).getByRole("button", { name: "Add input" }));
  await user.click(within(section).getByRole("button", { name: "Upload file" }));
  const input = section.querySelector('input[type="file"]');
  if (!input) throw new Error("The file input is missing.");
  fireEvent.change(input, { target: { files: [new File(["x"], "n.png")] } });
  return () => flush(async () => finish(stored));
}

it("ignores an upload that finishes after the mandate basis changed", async () => {
  const { act, user } = setup([]);
  await openForm(user);
  const finish = await startUpload(user);
  await choose(user, "Start", "c2");
  await finish();
  await user.click(screen.getByRole("button", { name: "Start exploration" }));
  expect(act.mock.calls[0]?.[1].mandate.inputs).toEqual({});
});

it("keeps an upload that finishes while the basis is unchanged", async () => {
  const { act, user } = setup([]);
  await openForm(user);
  const finish = await startUpload(user);
  await finish();
  await user.click(screen.getByRole("button", { name: "Start exploration" }));
  expect(act.mock.calls[0]?.[1].mandate.inputs).toEqual({ img: { location: "project", path: stored.path } });
});

it("keeps a just accepted group read-only when no activity snapshot has arrived", () => {
  card(group({ finished: false }));
  expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
  expect(screen.queryByRole("button", { name: /Adopt try/ })).toBeNull();
  expect(screen.getByText("Awaiting completion")).toBeInTheDocument();
});

function protectedSetup(tab: Partial<Tab>, effective?: Change["rubric"], warning?: string) {
  const act = vi.fn().mockResolvedValue(undefined);
  const full: Tab = {
    external: false,
    id: "t1",
    title: "T",
    tip: "c1",
    pending: null,
    draft: null,
    replying: false,
    ...tab,
  };
  const c1 = {
    ...change("c1", "a"),
    evaluation: effective ? { effective, observations: [], subjects: [], warning } : null,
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
    tabs: [full],
    active: "t1",
    activity: [],
    workspaces: [],
    changes: [c1],
    optimus: {
      description: { defaults: {} },
      list: [],
      records: [],
      activity: [],
      dismissed: [],
      stale: false,
      error: null,
    },
  };
  render(<Experiments saveDraft={vi.fn()} state={state} act={act} busy={false} tab={full} />);
  return { act, user: userEvent.setup() };
}
const extended: Schema["Rubric"] = {
  questions: [{ id: "x", text: "x", type: "boolean", scope: "sample", method: "judge" }],
  summaries: [],
};

it("protects the effective criteria when continuing a branch and offers a new branch from the start", async () => {
  const { act, user } = protectedSetup({}, extended);
  await openForm(user);
  expect(screen.getByText(/^x\b.*boolean/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Remove question x" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "New branch from here" }));
  expect(act).toHaveBeenCalledWith("open", { tip: "c1", from: "t1" });
});

it("leaves the criteria editable on an explicit empty split", async () => {
  const { user } = protectedSetup({ basis: "c1" }, extended);
  await openForm(user);
  await user.click(screen.getByRole("button", { name: "Remove question x" }));
  expect(screen.queryByText(/^x\b.*boolean/)).toBeNull();
  expect(screen.queryByRole("button", { name: "New branch from here" })).toBeNull();
});

it("blocks exploring from a change whose evaluation carries a warning", async () => {
  const { user } = protectedSetup({}, extended, "Extension record missing.");
  await openForm(user);
  expect(screen.getByText(/Extension record missing/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Start exploration" })).toBeDisabled();
});

it("copies a closed mandate into an independent request and keeps exact settings when editing a budget", async () => {
  const saved = report("r1", "c2", [donorCondition]);
  const initial: Schema["Mandate"] = {
    ...saved.mandate,
    start: "c3",
    donor: "c1",
    references: ["c2"],
    first_idea: "Try sky",
    seconds: 90,
    work_limits: { seconds: 17 },
    controls: { randomness: [{ path: "/seed", policy: "fixed", start: "9223372036854776526" }] },
    inputs: { photo: { location: "external", path: "/original.png" } },
    execution_inputs: {},
    rubric: { questions: [], summaries: [] },
    objective: null,
  };
  saved.mandate = initial;
  const { act, user } = card(group(), {
    description: { defaults: { work_limits: { seconds: 60 } } },
    list: [],
    records: [saved],
    activity: [],
    dismissed: [],
    stale: false,
    error: null,
  });
  await user.click(screen.getByRole("button", { name: "New exploration from these settings" }));
  expect(screen.getByLabelText("Goal")).toHaveValue(initial.goal);
  fireEvent.change(screen.getByLabelText("Tries"), { target: { value: "9" } });
  await user.click(screen.getByRole("button", { name: "Start exploration" }));
  expect(act).toHaveBeenCalledWith("explore", { tab: "t1", mandate: { ...initial, max_tries: 9 } });
  expect(saved.mandate.max_tries).toBe(1);
});

it("requires an explicit choice when reusing an interrupted search with a changed inherited definition", async () => {
  const saved = report("r1", "c2", []);
  saved.phase = "interrupted";
  saved.ended_at = null;
  saved.active = ["stale-operation"];
  saved.mandate.start = "c1";
  const prior = { id: "a", text: "Older text", type: "boolean", scope: "sample", method: "judge" } as const;
  saved.mandate.rubric = { questions: [prior], summaries: [] };
  const { act, user } = card(group(), {
    description: { defaults: {} },
    list: [],
    records: [saved],
    activity: [],
    dismissed: [],
    stale: false,
    error: null,
  });
  expect(screen.queryByText("Pending work: stale-operation")).toBeNull();
  await user.click(screen.getByRole("button", { name: "New exploration from these settings" }));
  const submit = screen.getByRole("button", { name: "Start exploration" });
  expect(submit).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Use current inherited checks" }));
  await user.click(submit);
  expect(act.mock.calls[0]?.[1].mandate.rubric.questions).toEqual([{ ...prior, text: "a" }]);
  expect(saved.mandate.rubric.questions).toEqual([prior]);
});
