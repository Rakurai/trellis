import { Alert, Box, Button, Chip, Stack, TextField, Typography } from "@mui/material";
import { useState } from "react";
import { type StudioProps, type Tab, type Json, request, fileUrl } from "./studio";

export function Conversation({state,act,busy,tab}:StudioProps & {tab:Tab}) {
  const [text,setText]=useState(()=>sessionStorage.getItem(tab.id)??"");
  const [files,setFiles]=useState<Json[]>([]);
  const [error,setError]=useState("");
  const entries:Json[]=tab.thread?.entries??[];
  const update=(value:string)=>{ setText(value);sessionStorage.setItem(tab.id,value); };
  const send=async()=>{
    try {
      if(tab.replying) await act("stop_reply",{tab:tab.id,id:entries.at(-1)?.id});
      else {
        await act("send",{tab:tab.id,text,attachments:files.map(file=>file.id)});
        update("");
        setFiles([]);
      }
      setError("");
    }catch(e){setError((e as Error).message);}
  };
  return <Stack spacing={1} sx={{p:1.5,flex:1,minHeight:0}}>
    {!state.agent&&<Alert severity="info">Configure the Studio model and ANTHROPIC_API_KEY to chat. Direct changes are available.</Alert>}
    <Stack spacing={1} sx={{flex:1,overflow:"auto"}}>
      {entries.map(entry=><Box key={entry.id} sx={{p:1,borderRadius:1,bgcolor:entry.kind==="operator"?"#21304b":"#1c1d23"}}>
        <Typography variant="caption">{entry.kind==="operator"?"You":"Studio · "+entry.state}</Typography>
        <Typography variant="body2" sx={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{entry.text}</Typography>
        {entry.attachments?.map((id:string,i:number)=><Button size="small" key={id} href={fileUrl(id)} target="_blank">Attachment {i+1}</Button>)}
        {entry.failure&&<Alert severity="warning">{entry.failure.what_failed} {entry.failure.detail}</Alert>}
      </Box>)}
    </Stack>
    {error&&<Alert severity="error">{error}</Alert>}
    {tab.replying&&<Typography variant="caption">Studio is replying and may revise this draft.</Typography>}
    {files.map(file=><Chip key={file.id} label={file.name} onDelete={()=>setFiles(files.filter(f=>f.id!==file.id))}/>)}
    <TextField label="Message Studio" multiline minRows={2} maxRows={8} disabled={!state.agent} value={text} onChange={e=>update(e.target.value)}/>
    <Stack direction="row" sx={{justifyContent:"space-between"}}>
      <Button component="label" disabled={!state.agent||busy}>Attach<input type="file" hidden onChange={async e=>{
        const file=e.target.files?.[0]; if(!file)return;
        const data=new FormData();data.append("file",file);
        try{const uploaded=await request("upload",data);setFiles(old=>[...old,uploaded]);}catch(e){setError((e as Error).message);}
      }}/></Button>
      <Button variant="contained" disabled={!state.agent||busy||(!tab.replying&&!text.trim())} onClick={send}>{tab.replying?"Stop":"Send"}</Button>
    </Stack>
  </Stack>;
}
