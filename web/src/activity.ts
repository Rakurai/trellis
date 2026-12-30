import { createContext, useContext, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { Change, Schema } from "./studio";

type Message = Schema["Message"];
type Snapshot = Schema["FeedSnapshot"];
export type Item = Snapshot["items"][number];
export type Entry = Snapshot["history"][number] & {key: number};
export type Feed = Omit<Snapshot,"history"|"type"> & {disconnected:boolean; history:Entry[]; sequence:number};
export const empty: Feed = {scope:null, loam:"connecting", gap:false, disconnected:false, items:[],history_limit:0,history:[],sequence:0};
export const ActivityContext = createContext(empty);

export function useFeed(scope?:string|null) {
  const feed = useContext(ActivityContext);
  if (scope === undefined || scope === feed.scope) return feed;
  return feed.disconnected ? {...empty,disconnected:true} : empty;
}

/** A fresh snapshot replaces even the history. Complete live readings carry no history. */
export function receive(feed:Feed, message:Message):Feed {
  switch (message.type) {
    case "snapshot": {
      let sequence = feed.sequence;
      // Reuse keys for the same observations, including repeated identical entries.
      // Reconnecting while reading must not count the old history as unread.
      const seen = new Map<string,number[]>();
      if (feed.scope===message.scope) {
        for (const {key,...event} of feed.history) {
          const id=JSON.stringify(event);
          const keys=seen.get(id);
          if(keys)keys.push(key);
          else seen.set(id,[key]);
        }
      }
      const history = message.history.map(entry => ({...entry,key:seen.get(JSON.stringify(entry))?.shift()??++sequence}));
      return {...message, history, sequence, disconnected:false,
        gap: message.gap || (feed.scope===message.scope && (feed.disconnected || feed.gap))};
    }
    case "activity":
      return {...feed,...message,gap:feed.gap || message.gap};
    case "event": {
      const sequence = feed.sequence + 1;
      const history = feed.history.slice();
      const at = Date.parse(message.at);
      let index = history.length;
      while(index && Date.parse(history[index-1]!.at)>at) index--;
      history.splice(index,0,{...message,key:sequence});
      const overflow = history.length > feed.history_limit;
      if(overflow) history.shift();
      return {...feed,history,sequence,gap:feed.gap || overflow};
    }
  }
}

export function useActivity() {
  const client = useQueryClient();
  const [feed,setFeed] = useState(empty);
  useEffect(()=>{
    let source:EventSource;
    let retry:number|undefined;
    let timer: number|undefined;
    let initial = true;
    const refresh = () => {
      if (timer === undefined) timer = window.setTimeout(()=>{
        timer = undefined;
        void client.invalidateQueries({queryKey:["state"]},{cancelRefetch:false});
      },180);
    };
    function read(event: MessageEvent<string>) {
      const message:Message = JSON.parse(event.data);
      setFeed(previous=>receive(previous,message));
      if (message.type==="snapshot") {
        if(!initial) refresh();
        initial=false;
      } else if(message.type==="event" && ["sample_retained","completed","failed","stopped","interrupted"].includes(message.kind)) refresh();
    }
    const names = ["snapshot","activity","event"];
    function connect() {
      source = new EventSource("/api/activity");
      for (const name of names) source.addEventListener(name,read);
      source.onerror=()=>{
        setFeed(previous=>({...previous,disconnected:true}));
        if(source.readyState===EventSource.CLOSED)retry=window.setTimeout(connect,3000);
      };
    }
    connect();
    return ()=>{
      window.clearTimeout(timer);
      window.clearTimeout(retry);
      for (const name of names) source.removeEventListener(name,read);
      source.onerror=null;
      source.close();
    };
  },[client]);
  return feed;
}

export function operation(item:Item|Entry) {
  return (item.source==="Studio"?"studio:":"loam:")+item.root;
}

export function belongs(item:Item|Entry, change:Change) {
  return item.source!=="Studio" && (item.change_id === change.id || item.id === change.id ||
    change.runs.some(r=>r.id===item.id) || change.observations.some(o=>o.id===item.id));
}

function childState(item:Item) {
  if (item.state==="stopping") return "stopping";
  if (item.source!=="Studio" && (item.state==="queued" || item.wait)) return "waiting";
  return "active";
}

/** Cards and roots follow the child still doing work, then one waiting to start. */
export function headline(items:Item[]) {
  const active = items.filter(item=>childState(item)==="active");
  return active.find(item=>item.source!=="Studio" && item.progress)
    ?? active[0] ?? items.find(item=>childState(item)==="waiting") ?? items[0]!;
}

export function stateOf(items:Item[]) {
  return childState(headline(items));
}

export function stale(feed:Feed, item:Item) {
  return feed.disconnected || (feed.loam!=="live" && item.source!=="Studio");
}

export function reading(item:Item) {
  if (item.source==="Studio") return item.phase;
  const {progress,phase,draw,attempt} = item;
  return [attempt && "Attempt "+attempt,draw && "Draw "+draw,phase,
    progress && progress.label!==phase && progress.label,
    progress && progress.value+"/"+progress.maximum].filter(Boolean).join(" · ");
}
