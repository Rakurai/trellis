import { Alert, Box, Button, Chip, Stack, TextField, Typography } from "@mui/material";
import { useState } from "react";
import { type StudioProps, type Tab, upload, fileUrl } from "./studio";

import { useUnsent } from "./unsent";
import { changeLabel, draftBasis } from "./TabSidebar";

export function Conversation({state,act,busy,tab}:StudioProps & {tab:Tab}) {
  const {text,files,change}=useUnsent(state.project?.path ?? "", tab.id);
  const tip=state.changes?.find(item=>item.id===tab.tip);
  const basis=draftBasis(tab,tip);
  const parent=state.changes?.find(item=>item.id===basis);
  const last=tab.entries?.at(-1);
  const reserved=last&&"search" in last&&!last.adopted&&!last.dismissed;
  const [error,setError]=useState("");
  const entries=tab.thread?.entries??[];
  const send=async()=>{
    try {
      const reply=entries.at(-1); if(tab.replying&&reply) await act("stop_reply",{tab:tab.id,id:reply.id});
      else {
        const sent={text,files};
        await act("send",{tab:tab.id,text:sent.text,attachments:sent.files.map(file=>file.id)});
        change(now=>({text:now.text===sent.text?"":now.text,files:now.files.filter(file=>!sent.files.some(s=>s.id===file.id))}));
      }
      setError("");
    }catch(e){setError((e as Error).message);}
  };
  return <Stack spacing={1} sx={{p:1.5,flex:1,minHeight:0}}>
    <Typography variant="subtitle2" color="primary">
      {tab.title || "Untitled branch"} / {parent ? changeLabel(parent) : basis || "No parent"}
    </Typography>
    <Typography variant="caption" color="text.secondary">
      {reserved || tab.pending ? "Studio can inspect while work is pending." :
        tab.draft ? "Studio can edit this draft. Only you can approve it." : "Studio can draft a change here. Only you can approve it."}
    </Typography>
    {!state.agent&&<Alert severity="info">Configure the Studio model and ANTHROPIC_API_KEY to chat. Direct changes are available.</Alert>}
    <Stack spacing={1} sx={{flex:1,overflow:"auto"}}>
      {entries.map(entry=><Box key={entry.id} sx={{p:1,borderRadius:1,bgcolor:entry.kind==="operator"?"#21304b":"#1c1d23"}}>
        <Typography variant="caption">{entry.kind==="operator"?"You":"Studio · "+entry.state}</Typography>
        <Typography variant="body2" sx={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{entry.text}</Typography>
        {entry.kind==="operator"&&entry.attachments?.map((id:string,i:number)=><Button size="small" key={id} href={fileUrl(id)} target="_blank">Attachment {i+1}</Button>)}
        {entry.kind==="agent"&&entry.failure&&<Alert severity="warning">{entry.failure.what_failed} {entry.failure.detail}</Alert>}
      </Box>)}
    </Stack>
    {error&&<Alert severity="error">{error}</Alert>}
    {tab.replying&&<Typography variant="caption">Studio is replying and may revise this draft.</Typography>}
    {files.map(file=><Chip key={file.id} label={file.name} onDelete={()=>change(now=>({...now,files:now.files.filter(f=>f.id!==file.id)}))}/>)}
    <TextField label="Message Studio" multiline minRows={2} maxRows={8} disabled={!state.agent} value={text} onChange={e=>change(now=>({...now,text:e.target.value}))}/>
    <Stack direction="row" sx={{justifyContent:"space-between"}}>
      <Button component="label" disabled={!state.agent||busy}>Attach<input type="file" hidden onChange={async e=>{
        const file=e.target.files?.[0]; if(!file)return;

        try{const uploaded=await upload(file,state.project?.path);change(now=>({...now,files:[...now.files,{ id: uploaded.id, name: uploaded.name }]}));}catch(e){setError((e as Error).message);}
      }}/></Button>
      <Button variant="contained" disabled={!tab.replying&&(!state.agent||busy||!text.trim())} onClick={send}>{tab.replying?"Stop":"Send"}</Button>
    </Stack>
  </Stack>;
}
