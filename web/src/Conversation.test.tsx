import { beforeEach, expect, it, vi } from "vitest";
import { act as flush, fireEvent, render, screen } from "@testing-library/react";

import { Conversation } from "./Conversation";
import type { Act, StudioState, Tab } from "./studio";

type Entry = NonNullable<Tab["thread"]>["entries"][number];
type Selected = { path: string; label: string };
const drawer = vi.hoisted(() => ({ selected: [] as Selected[] }));
vi.mock("./Pictures", () => ({ usePictures: () => ({ selected: drawer.selected }) }));

const STATE: StudioState = {agent:true, service:false, project:null, active:"t1", changes:[], activity:[], errors:[],
  tabs:[], workspaces:[], suggested_directory:"", limits:{}, adapters:[], description:{}};
const tab:Tab = { id:"t1", title:"T", tip:null, pending:null, draft:null, replying:false, external:false };
const picture = (name: string): Selected => ({ path: "/p/" + name + ".png", label: name });
const operator: Entry = { kind: "operator", id: "o1", text: "make it warmer", attachments: [], sent_at: "2026-01-01T00:00:00Z" };
const reply = (id: string, state: "streaming" | "completed"): Entry =>
  ({ kind: "agent", id, message_id: "m" + id, text: "ok", state, failure: null });
const withEntries = (entries: Entry[], more: Partial<Tab> = {}): Tab =>
  ({ ...tab, ...more, thread: { id: "th", branch: "t1", parent: null, shared: 0, revision: 0, entries } });
const box = () => screen.getByRole("textbox", { name: "Message Studio" });
const type = (text: string) => fireEvent.change(box(), { target: { value: text } });
const send = () => flush(async () => fireEvent.click(screen.getByRole("button", { name: "Send" })));
const view = (act: Act, current = tab, project = "/a") =>
  <Conversation state={{ ...STATE, project: { path: project, name: project, adapter: "test", defaults: {}, settings: {} } }}
    act={act} busy={false} saveDraft={vi.fn()} tab={current} />;

beforeEach(() => { sessionStorage.clear(); drawer.selected = []; });

it("keeps text typed while a send is in flight and clears only what was sent", async () => {
  let accept: () => void = () => {};
  const act = vi.fn(() => new Promise<void>((resolve) => { accept = resolve; }));
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  type("first");
  await send();
  type("second");
  await flush(async () => accept());
  expect(box()).toHaveValue("second");
});

it("clears the message once its send is accepted", async () => {
  const act = vi.fn(async () => {});
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  type("hello");
  await send();
  expect(box()).toHaveValue("");
});

it("restores only the originating branch and project, including attachments that arrive after a switch", async () => {
  let resolve!: (response: Response) => void;
  vi.stubGlobal("fetch", () => new Promise<Response>(finish => { resolve = finish; }));
  const at = (path: string, id: string) => view(vi.fn(), { ...tab, id }, path);
  const {rerender, container} = render(at("/a","one"));
  try {
    type("saved here");
    fireEvent.change(container.querySelector('input[type=file]')!, {target:{files:[new File(["a"],"reference.png")]}});
    rerender(at("/a","two"));
    expect(box()).toHaveValue("");
    rerender(at("/b","one"));
    expect(box()).toHaveValue("");
    type("other project");
    await flush(async()=>resolve(Response.json({name:"reference.png",id:"a1"})));
    expect(screen.queryByText("reference.png")).toBeNull();
    rerender(at("/a","one"));
    expect(box()).toHaveValue("saved here");
    expect(screen.getByText("reference.png")).toBeInTheDocument();
    rerender(at("/b","one"));
    expect(box()).toHaveValue("other project");
  } finally {
    vi.unstubAllGlobals();
  }
});

it("returns a refused message to an untouched composer", async () => {
  const act = vi.fn(async () => { throw new Error("Not accepted."); });
  render(view(act));
  type("try this");
  await send();
  expect(box()).toHaveValue("try this");
  expect(screen.getByText("Not accepted.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Restore unsent message" })).toBeNull();
});

it("keeps newer typing after a refusal and recovers the failed message on request", async () => {
  let refuse: (error: Error) => void = () => {};
  const act = vi.fn(() => new Promise<void>((_, reject) => { refuse = reject; }));
  render(view(act));
  type("failed idea");
  await send();
  type("newer idea");
  await flush(async () => refuse(new Error("Not accepted.")));
  expect(box()).toHaveValue("newer idea");
  fireEvent.click(screen.getByRole("button", { name: "Restore unsent message" }));
  expect(box()).toHaveValue("failed idea\n\nnewer idea");
  expect(screen.queryByRole("button", { name: "Restore unsent message" })).toBeNull();
});

it("lets a refusal land in the original branch after the operator switched away and typed again", async () => {
  let refuse: (error: Error) => void = () => {};
  const act = vi.fn(() => new Promise<void>((_, reject) => { refuse = reject; }));
  const at = (id: string) => view(act, { ...tab, id });
  const { rerender } = render(at("one"));
  type("sent from one");
  await send();
  rerender(at("two"));
  rerender(at("one"));
  type("typed after return");
  await flush(async () => refuse(new Error("Not accepted.")));
  expect(box()).toHaveValue("typed after return");
  rerender(at("two"));
  expect(box()).toHaveValue("");
  expect(screen.queryByRole("button", { name: "Restore unsent message" })).toBeNull();
  rerender(at("one"));
  fireEvent.click(screen.getByRole("button", { name: "Restore unsent message" }));
  expect(box()).toHaveValue("sent from one\n\ntyped after return");
});

it("sends the included pictures in order, honors a removal, and includes them again for the next message", async () => {
  drawer.selected = ["a", "b", "c", "d"].map(picture);
  const act = vi.fn(async () => {});
  render(view(act));
  expect(screen.getAllByText(/^[abcd]$/)).toHaveLength(4);
  fireEvent.click(screen.getByLabelText("Remove b from message"));
  expect(screen.queryByText("b")).toBeNull();
  type("compare");
  await send();
  expect(act).toHaveBeenLastCalledWith("send", { tab: "t1", text: "compare", attachments: [],
    pictures: ["/p/a.png", "/p/c.png", "/p/d.png"] });
  expect(screen.getByText("b")).toBeInTheDocument();
  type("again");
  await send();
  expect(act).toHaveBeenLastCalledWith("send", expect.objectContaining({ pictures: drawer.selected.map(p => p.path) }));
});

it("forgets an exclusion when the picture leaves the drawer", () => {
  drawer.selected = [picture("a")];
  const { rerender } = render(view(vi.fn()));
  fireEvent.click(screen.getByLabelText("Remove a from message"));
  drawer.selected = [];
  rerender(view(vi.fn()));
  drawer.selected = [picture("a")];
  rerender(view(vi.fn()));
  expect(screen.getByText("a")).toBeInTheDocument();
});

it("shows the pictures a sent message referenced and keeps them when the drawer changes", () => {
  const sent: Entry = { ...operator, pictures: [{ path: "/gone.png", label: "Red kite", kind: "output" }] };
  drawer.selected = [picture("other")];
  render(view(vi.fn(), withEntries([sent])));
  expect(screen.getByRole("link", { name: "Red kite" })).toHaveAttribute("href", "/api/file?path=%2Fgone.png");
});

it("stops the reply that is actually streaming, not just the last entry", async () => {
  const act = vi.fn(async () => {});
  render(view(act, withEntries([operator, reply("r1", "streaming"), { ...operator, id: "o2" }], { replying: true })));
  await flush(async () => fireEvent.click(screen.getByRole("button", { name: "Stop" })));
  expect(act).toHaveBeenCalledWith("stop_reply", { tab: "t1", id: "r1" });
});

const edited = (summary: string) => withEntries([operator, reply("r1", "completed")], {
  draft: { draft_id:"d1", revision:3, source:{kind:"instruction"}, context:"" },
  undo: { draft_id: "d1", revision: 3, summary, reply_id: "r1" },
});

it("offers Undo for the agent's current revision and reports a refused undo", async () => {
  const act = vi.fn(async () => { throw new Error("The draft changed."); });
  render(view(act, edited("Raised steps")));
  expect(screen.getByText(/Raised steps/)).toBeInTheDocument();
  await flush(async () => fireEvent.click(screen.getByRole("button", { name: "Undo" })));
  expect(act).toHaveBeenCalledWith("undo_edit", { tab: "t1", draft_id: "d1", revision: 3 });
  expect(screen.getByText("The draft changed.")).toBeInTheDocument();
});

it("shows the edit but withdraws Undo once the draft moved on", () => {
  const moved = { ...edited("Raised steps"), draft: { draft_id:"d1", revision:4, source:{kind:"instruction"}, context:"" } };
  render(view(vi.fn(), moved));
  expect(screen.getByText(/Raised steps/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
});

it("keeps each refused picture set across a drawer change and a second refusal", async () => {
  let refuse!: (error: Error) => void;
  const act=vi.fn(()=>new Promise<void>((_,reject)=>{refuse=reject;}));
  drawer.selected=[picture("a"),picture("b")];
  const {rerender}=render(view(act));
  fireEvent.click(screen.getByLabelText("Remove b from message"));
  type("first");
  await send();
  drawer.selected=[picture("c")];
  rerender(view(act));
  type("second");
  await flush(async()=>refuse(new Error("Refused")));
  await send();
  type("third");
  await flush(async()=>refuse(new Error("Refused")));
  fireEvent.click(screen.getByRole("button",{name:"Restore unsent message"}));
  expect(box()).toHaveValue("first\n\nsecond\n\nthird");
  await send();
  expect(act).toHaveBeenLastCalledWith("send",expect.objectContaining({pictures:["/p/a.png","/p/c.png"]}));
});

it("offers a previous page's pending message without replaying it", async()=>{
  const act=vi.fn(async()=>{});
  sessionStorage.setItem('unsent:["/a","t1"]',JSON.stringify({
    text:"later", files:[], pending:{text:"pending",files:[{id:"uploaded",name:"sky.png"}],pictures:[picture("a")]},
  }));
  render(view(act));
  expect(box()).toHaveValue("later");
  fireEvent.click(screen.getByRole("button",{name:"Restore unsent message"}));
  expect(box()).toHaveValue("pending\n\nlater");
  expect(screen.getByText("sky.png")).toBeInTheDocument();
  expect(act).not.toHaveBeenCalled();
  await send();
  expect(act).toHaveBeenCalledWith("send",expect.objectContaining({attachments:["uploaded"],pictures:["/p/a.png"]}));
});
