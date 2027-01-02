import { expect, it, vi } from "vitest";
import { renderProject as render } from "./renderProject";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Workspace } from "./Workspace";
import { ActivityContext, empty, receive } from "./activity";
import type { Change, StudioState, Tab } from "./studio";

it("jumps from a split to a grouped basis and from activity into a hidden attempt without creating branches", async () => {
  const act = vi.fn(async () => {});
  const jump = vi.fn();
  const original = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = jump;
  const owner: Tab = {
    id: "a",
    title: "Morning",
    tip: "D",
    pending: null,
    draft: null,
    replying: false,
    external: false,
    entries: [
      {
        search: "s",
        start: null,
        finished: true,
        adopted: "D",
        dismissed: false,
        follow_up: null,
        tries: [
          { change: "C", number: 1, linked: false },
          { change: "D", number: 2, linked: false },
          { change: "E", number: 3, linked: true },
        ],
      },
    ],
  };
  const split: Tab = { ...owner, id: "b", title: "Sky", basis: "D", entries: [], parent_tab: "a" };
  const renamed: Tab = { ...owner, id: "renamed", title: "Preserved", tip: "E", entries: [{ change: "E", prior: [] }] };
  const changes = ["C", "D", "E"].map((id): Change => ({
    id,
    summary: "Image " + id,
    parent: null,
    references: [],
    submission: { kind: "instruction", context: "", summary: id === "D" ? "Harbor" : null },
    eligible: true,
    artifact_present: true,
    interrupted: false,
    queued: false,
    outcome: "completed",
    adapter: { name: "demo", revision: "1" },
    accepted_at: "2026-01-01T00:00:00Z",
    phase: "done",
    runs: [],
    observations: [],
    combined: [],
  }));
  const state: StudioState = {
    project: { name: "test", path: "/p", adapter: "demo", activity_scope: "p" },
    service: false,
    agent: false,
    suggested_directory: "",
    limits: {},
    adapters: [],
    description: {},
    tabs: [owner, split, renamed],
    active: "b",
    changes,
    activity: [],
    errors: [],
    workspaces: [],
  };
  const feed = receive(empty, {
    type: "snapshot",
    scope: "p",
    loam: "live",
    gap: false,
    items: [],
    history_limit: 1,
    history: [
      {
        type: "event",
        source: "Loam",
        change_id: "C",
        id: "C",
        root: "C",
        at: "2026-01-01T00:00:00Z",
        kind: "completed",
        level: "summary",
        label: "Completed",
      },
    ],
  });
  const view = (active: string) => (
    <ActivityContext.Provider value={feed}>
      <Workspace act={act} busy={false} saveDraft={vi.fn()} state={{ ...state, active }} />
    </ActivityContext.Provider>
  );
  const focusedChange = (id: string) => waitFor(() => {
    const timeline = screen.getByRole("main", { name: "Branch timeline" });
    const card = screen.getByRole("article", { name: "Change " + id });
    const target = document.activeElement as HTMLElement;
    expect(timeline).not.toHaveFocus();
    expect(timeline).toContainElement(target);
    if (!card.contains(target)) expect(within(target).getByRole("article")).toBe(card);
  });
  try {
    const { rerender } = render(view("b"));
    expect(screen.queryByRole("article", { name: "Change D" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "View basis: Harbor" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("open", { tip: "D" }));
    rerender(view("a"));
    await focusedChange("D");
    const activity = within(screen.getByRole("region", { name: "Project activity" }));
    fireEvent.click(activity.getByRole("button", { name: /Image C/ }));
    fireEvent.click(within(activity.getByRole("log")).getByRole("button", { name: "Image C" }));
    await focusedChange("C");
    expect(act).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("article", { name: "Change E" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Locate try 3" }));
    await waitFor(() => expect(act).toHaveBeenLastCalledWith("open", { tip: "E" }));
    rerender(view("renamed"));
    await focusedChange("E");
  } finally {
    HTMLElement.prototype.scrollIntoView = original;
  }
});

it("keeps a preview selected across branches and opens its original gallery until the project closes", () => {
  const branch: Tab = {
    id: "a",
    title: "Morning",
    tip: null,
    pending: null,
    draft: null,
    replying: false,
    external: false,
    entries: [],
  };
  const state: StudioState = {
    project: { name: "test", path: "/p", adapter: "demo", activity_scope: "p" },
    service: false,
    agent: false,
    suggested_directory: "",
    limits: {},
    adapters: [],
    description: {},
    tabs: [branch, { ...branch, id: "b", title: "Evening" }],
    active: "a",
    changes: [],
    activity: [],
    errors: [],
    workspaces: [{ id: "w1", path: "canvas.json", previews: ["one.png", "two.png"], available: true }],
  };
  const act = vi.fn(async () => {});
  const view = (active: string, scope = "p") => (
    <Workspace
      act={act}
      busy={false}
      saveDraft={vi.fn()}
      state={{ ...state, active, project: { name: scope, path: "/" + scope, adapter: "demo", activity_scope: scope } }}
    />
  );
  const { rerender } = render(view("a"));
  fireEvent.click(screen.getByRole("button", { name: /Workspaces/ }));
  fireEvent.click(screen.getByRole("button", { name: /Select two.png/ }));
  expect(act).not.toHaveBeenCalled();
  rerender(view("b"));
  fireEvent.click(screen.getByRole("button", { name: /View selected two.png/ }));
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText(/2 of 2/)).toHaveTextContent("workspace w1");
  fireEvent.click(dialog.getByRole("button", { name: "Close view" }));
  expect(screen.getByText("1 of 4 selected")).toBeInTheDocument();
  rerender(view("b", "next"));
  expect(screen.queryByRole("region", { name: "Selected pictures" })).toBeNull();
});

it("retains an unsent first request and its file only on the original branch until Start succeeds", async () => {
  const act = vi.fn().mockRejectedValueOnce(new Error("Busy")).mockResolvedValue(undefined);
  const tab: Tab = {id:"first", title:"Lake", tip:null, pending:null, draft:null, replying:false, external:false, entries:[]};
  const view = (active: string, path="/lake", preparing=false) => (
    <Workspace act={act} busy={false} saveDraft={vi.fn()} state={{
      project:{name:"Lake",path,adapter:"demo",activity_scope:path}, agent:false,service:true,limits:{},description:{},
      preparing_workflow:preparing, suggested_directory:"",adapters:[],errors:[],active,
      tabs:[tab,{...tab,id:"other",title:"Other"}],changes:[],activity:[],workspaces:[]
    }} />
  );
  const start = () => screen.getByRole("button",{name:"Start draft"});
  const instruction = () => screen.getByRole("textbox",{name:"Describe a workflow"});
  const {rerender} = render(view("first"));
  fireEvent.change(instruction(),{target:{value:"Blue light"}});
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue(Response.json({
    id:"comfy/input/lake.png",name:"lake.png",path:"comfy/input/lake.png",media_type:"image/png",size:12
  })));
  try {
    fireEvent.change(screen.getByLabelText("Attach file"),{target:{files:[new File(["image"],"lake.png")]}});
    await screen.findByRole("button",{name:/Build input.*lake.png/});
  } finally { vi.unstubAllGlobals(); }
  rerender(view("other"));
  expect(instruction()).toHaveValue("");
  rerender(view("first","/second",true));
  expect(screen.queryByRole("textbox",{name:"Describe a workflow"})).toBeNull();
  rerender(view("first","/second"));
  expect(instruction()).toHaveValue("");
  rerender(view("first"));
  fireEvent.click(start());
  await screen.findByText("Busy");
  expect(instruction()).toHaveValue("Blue light");
  fireEvent.click(start());
  await waitFor(()=>expect(instruction()).toHaveValue(""));
  expect(act).toHaveBeenLastCalledWith("draft",expect.objectContaining({
    tab:"first",instruction:"Blue light",inputs:expect.objectContaining({
      lake:expect.objectContaining({path:"comfy/input/lake.png"})
    })
  }));
});
