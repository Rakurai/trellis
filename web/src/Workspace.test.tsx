import { expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Workspace } from "./Workspace";
import { ActivityContext, empty, receive } from "./activity";
import type { Change, StudioState, Tab } from "./studio";

it("jumps from a split to a grouped basis and from activity into a hidden attempt without creating branches",async()=>{
  const act=vi.fn(async()=>{});
  const jump=vi.fn();
  const original=HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView=jump;
  const owner:Tab={id:"a",title:"Morning",tip:"D",pending:null,draft:null,replying:false,external:false,
    entries:[{search:"s",start:null,finished:true,adopted:"D",dismissed:false,follow_up:null,
      tries:[{change:"C",number:1},{change:"D",number:2}]}]};
  const split:Tab={...owner,id:"b",title:"Sky",basis:"D",entries:[],parent_tab:"a"};
  const changes=["C","D"].map((id):Change=>({
    id,summary:"Image "+id, parent:null, references:[], submission:{kind:"instruction",context:""},
    eligible:true, artifact_present:true, interrupted:false, queued:false, outcome:"completed",
    adapter:{name:"demo",revision:"1"},accepted_at:"2026-01-01T00:00:00Z",phase:"done",
    runs:[],observations:[],combined:[],
  }));
  const state:StudioState={project:{name:"test",path:"/p",adapter:"demo",activity_scope:"p"},
    service:false, agent:false, suggested_directory:"", limits:{},adapters:[],description:{},
    tabs:[owner,split],active:"b",changes,activity:[],errors:[],workspaces:[]};
  const feed=receive(empty,{type:"snapshot",scope:"p",loam:"live",gap:false,items:[],history_limit:1,
    history:[{type:"event",source:"Loam",change_id:"C",id:"C",root:"C",at:"2026-01-01T00:00:00Z",kind:"completed",level:"summary",label:"Completed"}]});
  const view=(active:string)=><ActivityContext.Provider value={feed}>
    <Workspace act={act} busy={false} saveDraft={vi.fn()} state={{...state,active}}/>
  </ActivityContext.Provider>;
  try {
    const {rerender}=render(view("b"));
    expect(document.getElementById("change-D")).toBeNull();
    fireEvent.click(screen.getByRole("button",{name:/View basis/}));
    await waitFor(()=>expect(act).toHaveBeenCalledWith("open",{tip:"D"}));
    rerender(view("a"));
    await waitFor(()=>expect(document.getElementById("change-D")).toHaveFocus());
    const activity=within(screen.getByRole("region",{name:"Project activity"}));
    fireEvent.click(activity.getByRole("button",{name:/Image C/}));
    fireEvent.click(within(activity.getByRole("log")).getByRole("button",{name:"Image C"}));
    await waitFor(()=>expect(document.getElementById("change-C")).toHaveFocus());
    expect(act).toHaveBeenCalledTimes(1);
  } finally {
    HTMLElement.prototype.scrollIntoView=original;
  }
});
