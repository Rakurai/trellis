import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { studioQueries, type StudioProps } from "./studio";

vi.mock("./Workspace",()=>({
  Workspace:({state,act,saveDraft,busy}:StudioProps)=>{
    const tab=state?.tabs[0];
    if(!tab)return null;
    const draft=tab.draft;
    return <>
      <button disabled={busy} onClick={()=>draft&&act("submit",{tab:tab.id,draft})}>{draft?"Approve":"Accepted"}</button>
      <button onClick={()=>draft&&saveDraft(tab.id,draft)}>Save</button>
      <button onClick={()=>act("stop",{id:"job"})}>Stop</button>
      {tab.failed_inputs?.map(name => <span key={name}>Build {name}</span>)}
      {tab.failed_overrides?.map(name => <span key={name}>Override {name}</span>)}
      <output>{tab.pending ?? JSON.stringify(draft?.source)}</output>
    </>;
  }
}));

const state=(path:string)=>({project:{path,activity_scope:path},active:"tab",tabs:[{id:"tab",draft:{draft_id:"d",revision:1}}]});
const reply=(data:unknown,status=200)=>Response.json(data,{status});

function open(){
  const client=studioQueries();
  vi.stubGlobal("EventSource",class {addEventListener(){} removeEventListener(){} close(){}});
  onlineManager.setOnline(false);
  render(<QueryClientProvider client={client}><App/></QueryClientProvider>);
  return client;
}

afterEach(()=>{
  onlineManager.setOnline(true);
  vi.unstubAllGlobals();
});

it("keeps a submit accepted offline, and associates its ID only with its own failed refresh",async()=>{
  vi.stubGlobal("fetch",vi.fn()
    .mockResolvedValueOnce(reply(state("a")))
    .mockResolvedValueOnce(reply({action:"submit",id:"c1"}))
    .mockResolvedValueOnce(reply({detail:"unavailable"},503))
    .mockResolvedValueOnce(reply({action:"stop",id:null}))
    .mockResolvedValueOnce(reply({detail:"later failure"},503)));
  open();
  fireEvent.click(await screen.findByText("Approve"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Accepted c1.");
  expect(screen.queryByText("Approve")).toBeNull();
  fireEvent.click(screen.getByText("Stop"));
  await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("later failure"));
  expect(screen.getByRole("alert")).not.toHaveTextContent("c1");
  expect(screen.getByRole("status")).toHaveTextContent("c1");
});

it("hides the previous ID after a switch between acceptance and failed refresh",async()=>{
  let finish!: (r: Response)=>void;
  const refresh=new Promise<Response>(resolve=>{finish=resolve;});
  vi.stubGlobal("fetch",vi.fn()
    .mockResolvedValueOnce(reply(state("a")))
    .mockResolvedValueOnce(reply({action:"submit",id:"c1"}))
    .mockReturnValueOnce(refresh));
  const client=open();
  fireEvent.click(await screen.findByText("Approve"));
  await screen.findByText("c1");
  client.setQueryData(["state"],state("b"));
  finish(reply({detail:"unavailable"},503));
  expect(await screen.findByRole("alert")).not.toHaveTextContent("c1");
  expect(screen.getByText("Approve")).toBeEnabled();
});

it("issues Stop while an ordered save is still outstanding offline",async()=>{
  let saved!: (r: Response)=>void;
  const saving=new Promise<Response>(resolve=>{saved=resolve;});
  const requests: unknown[] = [];
  vi.stubGlobal("fetch",async (request: Request) => {
    if (request.method === "GET") return reply(state("a"));
    const body = await request.json();
    requests.push(body);
    return body.action === "save" ? saving : reply({action:body.action,id:null});
  });
  open();
  fireEvent.click(await screen.findByText("Save"));
  await waitFor(()=>expect(requests).toContainEqual(expect.objectContaining({action:"save"})));
  fireEvent.click(screen.getByText("Stop"));
  await waitFor(()=>expect(requests).toContainEqual(expect.objectContaining({action:"stop",project:"a",id:"job"})));
  saved(reply({action:"save",draft_id:"d",revision:2}));
});

it("clears a refused stale refresh on the next branch snapshot",async()=>{
  const selected={...state("a"),active:"other",tabs:[{id:"other",pending:"next"}]};
  vi.stubGlobal("fetch",vi.fn()
    .mockResolvedValueOnce(reply(state("a")))
    .mockResolvedValueOnce(reply({detail:"Active branch changed."},422))
    .mockResolvedValueOnce(reply(selected)));
  const client=open();
  await screen.findByText("Approve");
  await client.invalidateQueries({queryKey:["state"]});
  expect(await screen.findByRole("alert")).toHaveTextContent("Active branch changed.");
  await client.invalidateQueries({queryKey:["state"]});
  await screen.findByText("next");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("approves the exact large integer after a workflow refresh", async () => {
  let value = "9007199254740993";
  let submitted = "";
  vi.stubGlobal("fetch", async (request: Request) => {
    if (request.method === "POST") {
      submitted = await request.text();
      return reply({action:"submit",id:"c1"});
    }
    return new Response(`{"project":{"path":"a","activity_scope":"a"},"active":"tab","tabs":[{
      "id":"tab","draft":{"draft_id":"d","revision":1,"source":{"kind":"edits",
      "edits":[{"op":"replace","path":"/1/inputs/seed","value":${value}}]}},
      "pending":null}]}`, {headers:{"Content-Type":"application/json"}});
  });
  const client = open();
  await screen.findByText("Approve");
  value = "9007199254740995";
  await client.invalidateQueries({queryKey:["state"]});
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(value));
  fireEvent.click(screen.getByText("Approve"));
  await waitFor(() => expect(submitted).toMatch(/"value"\s*:\s*9007199254740995\b/));
});

it("shows only outstanding assignment failures as soon as a save is acknowledged", async () => {
  const initial = state("a");
  const tab = { ...initial.tabs[0], failed_inputs: ["film", "sky"], failed_overrides: ["sky"] };
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(reply({ ...initial, tabs: [tab] }))
    .mockResolvedValueOnce(reply({
      action: "save", draft_id: "d", revision: 2, failed_inputs: ["sky"], failed_overrides: [],
    })));
  open();
  expect(await screen.findByText("Build film")).toBeInTheDocument();
  expect(screen.getByText("Override sky")).toBeInTheDocument();
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(screen.queryByText("Build film")).toBeNull());
  expect(screen.queryByText("Override sky")).toBeNull();
  expect(screen.getByText("Build sky")).toBeInTheDocument();
});
