import { Alert, LinearProgress, Snackbar } from "@mui/material";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { request, type Json, type StudioState } from "./studio";
import { Workspace } from "./Workspace";

export function App() {
  const client=useQueryClient();
  const [pending,setPending]=useState(0);
  const [error,setError]=useState("");
  const query=useQuery<StudioState>({queryKey:["state"], queryFn:()=>request("state"),refetchInterval:1200});
  const act=useCallback(async(action:string,args:Json={})=>{
    const visible=action !== "save";
    if(visible) setPending(n=>n+1);
    try {
      const next=await request("action",{...args,action});
      await client.cancelQueries({queryKey:["state"]});
      client.setQueryData(["state"],next);
      setError("");
    } catch (e) {
      setError((e as Error).message);
      throw e;
    } finally {
      if(visible) setPending(n=>n-1);
    }
  },[client]);
  if(!query.data) return query.error?<Alert severity="error">{query.error.message}</Alert>:<LinearProgress/>;
  return <>
    <Workspace state={query.data} act={act} busy={pending>0}/>
    <Snackbar open={!!error} autoHideDuration={8500} onClose={()=>setError("")}>
      <Alert severity="error" sx={{whiteSpace:"pre-wrap"}} onClose={()=>setError("")}>{error}</Alert>
    </Snackbar>
  </>;
}
