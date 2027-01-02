import { Alert, Box } from "@mui/material";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { memo, useCallback, useRef } from "react";
import { FileProject, getState,send,type Act,type Ack,type Draft,type StudioProps,type StudioState } from "./studio";
import { Workspace } from "./Workspace";
import { ActivityContext, empty, useActivity } from "./activity";
import { viewportHeight } from "./theme";

const Project = memo(Workspace);

const key=["state"];
type Receipt = { project?: string; scope?: string | null; tab: string; ack: Ack };
class RefreshFailure extends Error {
  constructor(cause: unknown, readonly receipt: Receipt) {
    super(cause instanceof Error ? cause.message : String(cause), { cause });
  }
}

export function App() {
  const client=useQueryClient();
  const feed = useActivity();
  const accepted=useRef<Receipt | null>(null);
  const query=useQuery({
    queryKey:key,
    queryFn:async({signal})=>{
      // A receipt belongs only to the read following acceptance, never a later poll.
      const receipt=accepted.current;
      try {
        return await getState(signal);
      } catch(error) {
        if(receipt)throw new RefreshFailure(error,receipt);
        throw error;
      } finally {
        if(!signal.aborted && accepted.current===receipt)accepted.current=null;
      }
    },
    refetchInterval:({state:{data}})=>data?.tabs.some(t=>t.replying)||data?.optimus?.activity?.length?1200:4000,
  });
  const path=query.data?.project?.path;
  const active=query.data?.active??"";
  const scope=query.data?.project?.activity_scope;
  const projectKey=["command",path,scope];
  const {mutateAsync:command}=useMutation({
    mutationKey:projectKey,
    mutationFn:({request}:{tab:string;request:()=>Promise<Ack>})=>request(),
  });
  const busy=useIsMutating({mutationKey:projectKey,predicate:({state:{variables}})=>
    !!variables&&typeof variables==="object"&&"tab" in variables&&variables.tab===active})>0;
  const {mutateAsync:save}=useMutation({
    mutationKey:["save",path,scope],
    mutationFn:({project,tab,draft}:{project?:string;tab:string;draft:Draft})=>send(project,"save",{tab,draft}),
  });
  const saveDraft=useCallback<StudioProps["saveDraft"]>(async(tab,draft)=>{
    const result=await save({project:path,tab,draft});
    if(!result.draft_id||result.revision==null)throw new Error("Save was not acknowledged.");
    const revision=result.revision;
    const current=client.getQueryData<StudioState>(key)?.project;
    if(current?.path!==path||current?.activity_scope!==scope)return {draft_id:result.draft_id,revision};
    await client.cancelQueries({queryKey:key});
    client.setQueryData<StudioState>(key,state=>{
      if(!state||state.project?.path!==path||state.project?.activity_scope!==scope)return state;
      return {...state,tabs:state.tabs.map(t=>t.id===tab&&t.draft?.draft_id===draft.draft_id&&t.draft.revision===draft.revision?
        {...t,draft:{...draft,revision},
          failed_inputs:result.failed_inputs ?? t.failed_inputs,
          failed_overrides:result.failed_overrides ?? t.failed_overrides}:t)};
    });
    return {draft_id:result.draft_id,revision};
  },[client,path,scope,save]);
  const act=useCallback<Act>(async(...request)=>{
    const [action,args]=request;
    const tab=args&&"tab" in args&&typeof args.tab==="string"?args.tab:active;
    const draft=action==="submit" ? client.getQueryData<StudioState>(key)?.tabs.find(t=>t.id===tab)?.draft : null;
    if (action === "create") {
      try {
        await command({tab,request:()=>send(path,...request)});
      } finally {
        // Creation can change project scope before preparation settles.
        void client.invalidateQueries({queryKey:key});
      }
      return;
    }
    const ack=await command({tab,request:()=>send(path,...request)});
    const current=client.getQueryData<StudioState>(key)?.project;
    if(current?.path!==path||current?.activity_scope!==scope)return;
    await client.cancelQueries({queryKey:key});
    accepted.current=ack.id ? {project:path,scope,tab,ack} : null;
    if(ack.action==="submit"&&ack.id&&draft){
      client.setQueryData<StudioState>(key,state=>{
        if(!state||state.project?.path!==path||state.project?.activity_scope!==scope)return state;
        return {...state,tabs:state.tabs.map(t=>t.id===tab&&t.draft?.draft_id===draft.draft_id&&t.draft.revision===draft.revision?
          {...t,draft:null,pending:ack.id}:t)};
      });
    }
    void client.invalidateQueries({queryKey:key});
  },[client,path,scope,active,command]);

  const liveScope=feed===empty || (feed.disconnected&&query.data) ? undefined : feed.scope;
  const receipt=query.error instanceof RefreshFailure ? query.error.receipt : null;
  const ack=receipt&&receipt.project===path&&receipt.scope===scope&&receipt.tab===active&&
    (liveScope===undefined||liveScope===scope) ? receipt.ack : null;

  return <ActivityContext.Provider value={feed}>
    <Box sx={{height:viewportHeight, display:"flex", flexDirection:"column", overflow:"hidden"}}>
      {query.error&&<Alert severity="warning">{ack?.id&&`Accepted ${ack.id}. `}{query.data&&"Showing previous results. "}Refresh failed. {query.error.message}</Alert>}
      <FileProject.Provider value={path}><Project state={query.data} scope={liveScope} act={act} saveDraft={saveDraft} busy={busy}/></FileProject.Provider>
    </Box>
  </ActivityContext.Provider>;
}
