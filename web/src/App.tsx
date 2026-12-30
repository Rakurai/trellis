import { Alert, Box } from "@mui/material";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { memo, useCallback, useState } from "react";
import { getState,send,type Act,type Ack,type StudioProps,type StudioState } from "./studio";
import { Workspace } from "./Workspace";
import { ActivityContext, empty, useActivity } from "./activity";
import { viewportHeight } from "./theme";

const Project = memo(Workspace);

const key=["state"];
function acknowledged(state:StudioState|undefined,tab:string|undefined,ack:Ack){
  if(!state||ack.action!=="submit"||!ack.id)return state;
  return {...state,tabs:state.tabs.map(t=>t.id===tab?{...t,draft:null,pending:ack.id}:t)};
}

export function App() {
  const client=useQueryClient();
  const feed = useActivity();
  const [pending,setPending]=useState<Record<string,number>>({});
  const [ack,setAck]=useState<Ack|null>(null);
  const query=useQuery({
    queryKey:key,queryFn:({signal})=>getState(signal),
    refetchInterval:({state:{data}})=>data?.tabs.some(t=>t.replying)||data?.optimus?.activity?.length?1200:4000,
  });
  const path=query.data?.project?.path;
  const active=query.data?.active??"";
  const saveDraft=useCallback<StudioProps["saveDraft"]>(async(tab,draft)=>{
    const result=await send(path,"save",{tab,draft});
    if(!result.draft_id||result.revision==null)throw new Error("Save was not acknowledged.");
    await client.cancelQueries({queryKey:key});
    const revision=result.revision;
    client.setQueryData<StudioState>(key,state=>{
      if(!state||state.project?.path!==path)return state;
      return {...state,tabs:state.tabs.map(t=>t.id===tab&&t.draft?.draft_id===draft.draft_id&&t.draft.revision===draft.revision?
        {...t,draft:{...draft,revision}}:t)};
    });
    return {draft_id:result.draft_id,revision};
  },[client,path]);
  const act=useCallback<Act>(async(action,args)=>{
    const tab=args&&"tab" in args&&typeof args.tab==="string"?args.tab:active;
    const update=(n:number)=>setPending(old=>({...old,[tab]:(old[tab]??0)+n}));
    update(1);
    try {
      const result=await send(path,action,args);
      // The POST acknowledges the mutation. A later projection failure cannot undo acceptance.
      if(result.id)setAck(result);
      await client.cancelQueries({queryKey:key});
      client.setQueryData<StudioState>(key,data=>data?.project?.path===path?acknowledged(data,tab,result):data);
      void client.invalidateQueries({queryKey:key});
    } finally {
      update(-1);
    }
  },[client,path,active]);

  return <ActivityContext.Provider value={feed}>
    <Box sx={{height:viewportHeight, display:"flex", flexDirection:"column", overflow:"hidden"}}>
      {query.error&&<Alert severity="warning">{ack?.id&&`Accepted ${ack.id}. `}{query.data&&"Showing previous results. "}Refresh failed. {query.error.message}</Alert>}
      <Project state={query.data} scope={feed===empty || (feed.disconnected&&query.data) ? undefined : feed.scope} act={act} saveDraft={saveDraft} busy={(pending[active]??0)>0}/>
    </Box>
  </ActivityContext.Provider>;
}
