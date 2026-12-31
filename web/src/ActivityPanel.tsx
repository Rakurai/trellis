import ExpandLessIcon from "@mui/icons-material/ExpandLess";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import { Button, ToggleButton, ToggleButtonGroup } from "@mui/material";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { type Entry, type Item, headline, operation, reading, stale, stateOf, useFeed } from "./activity";
import { changeLabel } from "./TabSidebar";
import type { StudioState } from "./studio";
import "./activity.css";

type Props = {
  state?:StudioState;
  inTab?:Set<string>;
  focus?:string|null;
  onTab?:(tab:string)=>void;
  onBrowse?:(change:string)=>void;
};
const sources = ["All", "Studio","Loam","Agents","comfy-opt","ComfyUI"];
const terminal = new Set(["failed","completed","stopped","interrupted"]);

function short(id:string) {
  return id.length>12 ? id.slice(0,8)+"…" : id;
}

function elapsed(now:number, start:string) {
  const secs=Math.max(0,Math.floor((now-Date.parse(start))/1000));
  return [Math.floor(secs/60),secs%60].map(n=>String(n).padStart(2,"0")).join(":");
}

function clock(now:number,item:Item,unknown:boolean) {
  const until = unknown ? Date.parse(item.updated_at) : now;
  return `${elapsed(until,item.accepted_at)} total · ${elapsed(until,item.phase_at)} stage · ${elapsed(now,item.updated_at)} ago`;
}

/** Only explicit tab IDs and published evidence references can link activity to the workspace. */
function directory(state:StudioState|undefined, inTab:Set<string>|undefined) {
  const records = new Map<string,string>();
  const changes = new Map(state?.changes.map(change=>{
    records.set(change.id,change.id);
    for(const child of [...change.runs,...change.observations]) records.set(child.id,change.id);
    return [change.id,changeLabel(change)];
  }));
  const tabs = new Map(state?.tabs.map(tab=>[tab.id,tab]));
  return (item:Item|Entry)=>{
    if(item.source==="Studio") {
      const tab=tabs.get(item.tab);
      return {title:tab?.title||"Studio reply",tab:tab?.id, current:item.tab===state?.active};
    }
    const change=item.change_id ?? records.get(item.id);
    const title=change && changes.get(change);
    return {title:title||change||item.root,change:title ? change : undefined,
      current:Boolean(change && (inTab?.has(change)||tabs.get(state?.active??"")?.pending===change))};
  };
}

export function ActivityPanel({state,inTab,focus,onBrowse,onTab}:Props) {
  const feed=useFeed(state?.project?.activity_scope);
  const [open,setOpen]=useState(false);
  const [height,setHeight]=useState(310);
  const [now,setNow]=useState(Date.now);
  const [source,setSource]=useState("All");
  const [summary,setSummary]=useState(false);
  const [tabOnly,setTabOnly]=useState(false);
  const [selected,select]=useState("");
  const [held,hold]=useState<number|null>(null);
  const scrollTop=useRef(0);
  const log=useRef<HTMLDivElement>(null);
  const drag=useRef(0);
  const lookup=useMemo(()=>directory(state,inTab),[state,inTab]);
  const {history,items,disconnected,loam}=feed;
  useEffect(()=>{
    if(!items.length)return;
    const timer=window.setInterval(()=>setNow(Date.now()),1000);
    return ()=>window.clearInterval(timer);
  },[items.length]);

  const groups = new Map<string,Item[]>();
  for(const item of items){
    const id=operation(item);
    const group=groups.get(id);
    if(group)group.push(item);
    else groups.set(id,[item]);
  }
  const roots=[...groups.values()].map(group=>{
    const item=headline(group);
    return {item,group,info:lookup(item),status:stale(feed,item)?"stale":stateOf(group)};
  });
  const counts=["active","waiting","stopping","stale"].flatMap(status=>{
    const count=roots.filter(r=>r.status===status).length;
    return count ? [count+" "+status] : [];
  });
  const health=disconnected?"Feed stale":loam==="live"?"":loam==="connecting"?"Loam connecting":"Loam stale";
  const live=roots.filter(r=>r.status!=="stale");
  const head=roots.find(r=>operation(r.item)===selected)
    ?? live.find(r=>focus && r.info.change===focus)
    ?? live.find(r=>r.info.current) ?? live[0] ?? roots[0];
  const last=history.findLast(e=>terminal.has(e.kind));
  const title=head ? [head.info.title,head.status==="stale"&&"Last known",reading(head.item)].filter(Boolean).join(" · ")
    : last ? [lookup(last).title,last.label].join(" · ") : health ? "Current work unknown" : "No work in progress";

  const visible=useMemo(()=>history.filter(e=>(!summary||e.level==="summary")
    && (source==="All"||e.source===source) && (!tabOnly||lookup(e).current)
    && (!selected||operation(e)===selected)),[history,summary,source,tabOnly,lookup,selected]);

  const rows=useMemo(()=>open && visible.map(entry=>{
    const info=lookup(entry);
    const target=info.change ? ()=>onBrowse?.(info.change!) : info.tab ? ()=>onTab?.(info.tab!) : null;
    return <div key={entry.key} className="history-line">
      <time dateTime={entry.at}>{new Date(entry.at).toTimeString().slice(0,8)}</time>
      <span data-source={entry.source}>{entry.source}</span>
      <Button size="small" color="inherit" disabled={!target} onClick={target??undefined} title={info.title}>{info.title}</Button>
      <span data-kind={entry.kind}>{entry.label}</span>
      <Button size="small" color="inherit" title={"Focus on "+entry.root} onClick={()=>select(operation(entry))}>{short(entry.root)}</Button>
    </div>;
  }),[open,visible,lookup,onBrowse,onTab]);

  useLayoutEffect(()=>{
    if(open && log.current)log.current.scrollTop=scrollTop.current;
  },[open]);
  useLayoutEffect(()=>{
    const node=log.current;
    if(open && held===null && node)node.scrollTop=node.scrollHeight;
  },[open,visible,held,height,items.length]);
  const unread=held===null?0:visible.filter(e=>e.key>held).length;
  const resize=(next:number)=>setHeight(Math.min(window.innerHeight*.72,Math.max(180,next)));
  return <section className="project-activity" aria-label="Project activity">
    <Button className="activity-bar" color="inherit" aria-expanded={open} onClick={()=>setOpen(!open)}>
      <span>Activity</span>
      <strong data-health={health?"stale":head?"busy":"idle"}>{[...counts,health].filter(Boolean).join(" · ")||"Idle"}</strong>
      <span className="activity-title" title={title}>{title}</span>
      {head && <time>{clock(now,head.item,head.status==="stale")}</time>}
      {open?<ExpandMoreIcon fontSize="small"/>:<ExpandLessIcon fontSize="small"/>}
    </Button>
    <div hidden={!open}>
      <div className="activity-body" style={{height}}>
        <div className="activity-resize" role="separator" tabIndex={0} aria-label="Resize activity" aria-orientation="horizontal"
          aria-valuenow={height} aria-valuemin={180} aria-valuemax={Math.round(window.innerHeight*.72)}
          onKeyDown={e=>{if(e.key==="ArrowUp"||e.key==="ArrowDown"){e.preventDefault();resize(height+(e.key==="ArrowUp"?24:-24));}}}
          onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);drag.current=e.clientY+height;}}
          onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))resize(drag.current-e.clientY);}}/>
        <div className="activity-tools">
          <ToggleButtonGroup exclusive aria-label="History detail" value={summary?"Summary":"Detailed"} onChange={(_,value:string|null)=>{if(value)setSummary(value==="Summary");}}>
            <ToggleButton value="Detailed">Detailed</ToggleButton>
            <ToggleButton value="Summary">Summary</ToggleButton>
          </ToggleButtonGroup>
          <ToggleButton value="tab" selected={tabOnly} onChange={()=>setTabOnly(!tabOnly)}>This tab</ToggleButton>
          {selected&&<Button size="small" color="inherit" onClick={()=>select("")}>All operations ×</Button>}
          <ToggleButtonGroup sx={{maxWidth:"100%",overflowX:"auto"}} exclusive aria-label="Activity source" value={source} onChange={(_,value:string|null)=>{if(value)setSource(value);}}>
            {sources.map(name=><ToggleButton key={name} value={name}>{name}</ToggleButton>)}
          </ToggleButtonGroup>
          {feed.gap&&<span className="activity-gap">History may be incomplete</span>}
          {held!==null&&<Button className="activity-jump" size="small" variant="contained" onClick={()=>hold(null)}>Jump to live · {unread} new</Button>}
        </div>
        {roots.length>0&&<div className="operations">
          {roots.map(({group,item,info,status})=><div key={operation(item)}>
            <ToggleButton className="activity-operation" value={operation(item)} title={item.root} selected={selected===operation(item)} onChange={()=>select(selected===operation(item)?"":operation(item))}>
              {info.title} · {status} · {short(item.root)}
            </ToggleButton>
            {info.change&&<Button size="small" onClick={()=>onBrowse?.(info.change!)}>View card ↗</Button>}
            {info.tab&&<Button size="small" onClick={()=>onTab?.(info.tab!)}>View tab ↗</Button>}
            {group.map(child=><div className="activity-child" key={child.id}>
              <span title={child.id}>{child.kind} {short(child.id)} · {status==="stale"?"last known ":null}{child.state} · {child.source} · {reading(child)}</span>
              <time>{clock(now,child,status==="stale")}</time>
            </div>)}
          </div>)}
        </div>}
        <div className="activity-log" role="log" aria-live="off" aria-label="Activity history" ref={log}
          onScroll={e=>{
            const node=e.currentTarget;
            if(!open)return;
            scrollTop.current=node.scrollTop;
            const near=node.scrollHeight-node.clientHeight-node.scrollTop<8;
            hold(previous=>near?null:previous??feed.sequence);
          }}>
          {rows}
          {!visible.length&&<div className="empty-history">{history.length?"No matching activity":"No recent activity"}</div>}
        </div>
      </div>
    </div>
  </section>;
}
