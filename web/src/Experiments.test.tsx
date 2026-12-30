import { expect, it, vi } from "vitest";
import { act as flush, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Experiments } from "./Experiments";
import { type Schema, type Change, type Json, type StudioState, type Tab, type Upload, upload } from "./studio";

vi.mock("./studio", async (original) => ({ ...(await original<typeof import("./studio")>()), upload: vi.fn() }));

const change = (id: string, question: string): Change => ({
  id, parent: null, runs: [], observations: [], combined: [], eligible: true,
  rubric: { questions: [{ id: question, text: question, type: "boolean", scope:"sample", method:"judge" }], summaries: [] },
  submission: {kind:"instruction",context:""},artifact_present:true,queued:false,interrupted:false,references:[],adapter:{name:"example",revision:"1"},phase:"ready",accepted_at:"t", effective_controls: {},
});
const report = (id: string, changeId: string, conditions: Schema["Mandate"]["conditions"]): Schema["Report"] => ({
  id,phase:"ready",accepted_at:"t", ended_at: "t", mandate: { context:"",samples:1,scope:"example",max_tries:1,goal: `goal ${id}`, conditions }, tries: [{ number: 1,prescription:"",reason:"", started_at:"t",change: changeId, outcome: "completed" }],
});
const donorCondition = { type: "interpretive", text: "donor condition", reference: null } as const;

function setup(dismissed: string[], optimus: Json = {}) {
  const act = vi.fn().mockResolvedValue(undefined);
  const tab: Tab = { id: "t1", title: "T", tip: "c1", pending: null, draft: null, replying: false };
  const records = [report("r1", "c1", []), report("r2", "c2", [donorCondition]), report("r3", "c3", [])];
  const state: StudioState = {
    project: null, suggested_directory: "", adapters: [], description: { measurements: [] }, limits: {}, service: true, agent: true,
    errors: [], tabs: [tab], active: "t1", activity: [], workspaces: [],
    changes: [change("c1", "a"), change("c2", "b"), change("c3", "c")],
    optimus: { description: { defaults: {} }, list: records.map(({ id }) => ({ id,goal:id })), records, activity: [], dismissed, stale: false, error: null, ...optimus },
  };
  render(<Experiments saveDraft={vi.fn()} state={state} act={act} busy={false} tab={tab} />);
  return { act, user: userEvent.setup() };
}

async function choose(user: ReturnType<typeof userEvent.setup>, label: string, option: string) {
  await user.click(screen.getByRole("combobox", { name: label }));
  await user.click(await screen.findByRole("option", { name: new RegExp(option) }));
}

async function openForm(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: "New exploration" }));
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
  document.body.innerHTML = "";
  const after = await submittedMandate(["r2"]);
  expect(before.donor).toBe("c2");
  expect(before.conditions).toEqual([donorCondition]);
  expect(after).toEqual(before);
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

it("lets Stop work while another action is busy and shows stale data with its error", async () => {
  const act = vi.fn().mockResolvedValue(undefined);
  const tab: Tab = { id: "t1", title: "T", tip: null, pending: null, draft: null, replying: false };
  const running: Schema["Report"] = { id: "r9",phase:"ready",accepted_at:"t", mandate: { context:"",samples:1,scope:"example",max_tries:1,goal: "running goal", conditions: [] }, tries: [] };
  const state: StudioState = {
    project: null, suggested_directory: "", adapters: [], description: { measurements: [] }, limits: {}, service: true, agent: true,
    errors: [], tabs: [tab], active: "t1", activity: [], workspaces: [], changes: [],
    optimus: { description: {}, list: [{ id: "r9",goal:"running goal" }], records: [running], activity: [{ id: "r9", phase:"waiting",state: "running" }], dismissed: [], stale: true, error: "Optimus failed (exit 2, ref ab12cd34)." },
  };
  const user = userEvent.setup();
  render(<Experiments saveDraft={vi.fn()} state={state} act={act} busy={true} tab={tab} />);
  expect(screen.getByRole("alert")).toHaveTextContent(/last known.*exit 2/);
  await user.click(screen.getByRole("button", { name: /Explorations/ }));
  const header = screen.getByRole("button", { name: /running goal/ });
  header.focus();
  await user.keyboard("{Enter}");
  await user.click(screen.getByRole("button", { name: "Stop" }));
  expect(act).toHaveBeenCalledWith("stop_search", { id: "r9" });
});

const stored: Upload = { name: "n.png", path: ".trellis/attachments/1/n.png", id: "1", media_type: "image/png", size: 1 };

/** Adds an input named img to the construction inputs and starts an upload that the returned function completes. */
async function startUpload(user: ReturnType<typeof userEvent.setup>) {
  let finish: (value: Upload) => void = () => {};
  vi.mocked(upload).mockImplementationOnce(() => new Promise<Upload>((resolve) => { finish = resolve; }));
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
  await choose(user, "Donor", "c2");
  await user.click(screen.getByRole("button", { name: "Use donor" }));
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
