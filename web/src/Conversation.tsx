import { Alert, Box, Button, Chip, Stack, TextField, Typography } from "@mui/material";
import { useState } from "react";
import { type StudioProps, type Tab, upload, fileUrl } from "./studio";

/** What the operator has typed or attached for one tab and not yet sent. The two always travel together. */
type Attachment = { id: string; name: string };
type Unsent = { text: string; files: Attachment[] };
const slot = (tab: string) => `unsent:${tab}`;

function load(tab: string): Unsent {
  try {
    const kept: unknown = JSON.parse(sessionStorage.getItem(slot(tab)) ?? "null");
    if (kept && typeof kept === "object" && "text" in kept && "files" in kept && typeof kept.text === "string" && Array.isArray(kept.files)) {
      const files = kept.files.filter((item: unknown): item is Attachment =>
        !!item && typeof item === "object" && "name" in item && typeof item.name === "string" &&
        "id" in item && typeof item.id === "string");
      return { text: kept.text, files };
    }
  } catch {
    // Unreadable kept text is treated as none.
  }
  return { text: sessionStorage.getItem(tab) ?? "", files: [] };
}
function keep(tab: string, unsent: Unsent) {
  sessionStorage.removeItem(tab);
  if (unsent.text === "" && unsent.files.length === 0) sessionStorage.removeItem(slot(tab));
  else sessionStorage.setItem(slot(tab), JSON.stringify(unsent));
}
/** True when closing the tab would discard a message or attachment that was never sent. */
export function hasUnsent(tab: string): boolean {
  const unsent = load(tab);
  return unsent.text.trim() !== "" || unsent.files.length > 0;
}

export function Conversation({state,act,busy,tab}:StudioProps & {tab:Tab}) {
  const [unsent,setUnsent]=useState(()=>load(tab.id));
  const [error,setError]=useState("");
  const entries=tab.thread?.entries??[];
  // The stored copy is the truth: a send or upload that finishes later edits what is there now, not what was shown when it began.
  const change=(edit:(now:Unsent)=>Unsent)=>{ const next=edit(load(tab.id)); keep(tab.id,next); setUnsent(next); };
  const {text,files}=unsent;
  const send=async()=>{
    try {
      const reply=entries.at(-1); if(tab.replying&&reply) await act("stop_reply",{tab:tab.id,id:reply.id});
      else {
        const sent=load(tab.id);
        await act("send",{tab:tab.id,text:sent.text,attachments:sent.files.map(file=>file.id)});
        change(now=>({text:now.text===sent.text?"":now.text,files:now.files.filter(file=>!sent.files.some(s=>s.id===file.id))}));
      }
      setError("");
    }catch(e){setError((e as Error).message);}
  };
  return <Stack spacing={1} sx={{p:1.5,flex:1,minHeight:0}}>
    <Typography variant="caption" sx={{opacity:.8}}>Chat target · {tab.title||"Untitled tab"}</Typography>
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
