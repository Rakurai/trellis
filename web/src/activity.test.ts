import { expect, test } from "vitest";
import { empty, headline, operation, receive, stateOf, type Item } from "./activity";
import type { Schema } from "./studio";

const at="2026-03-01T13:00:00Z";
const event:Schema["Event"]={type:"event",id:"r",root:"c",change_id:"c",source:"Loam",at,kind:"failed",label:"Failed",level:"summary"};
const live:Schema["FeedActivity"]={type:"activity",scope:"p",loam:"live",gap:false,items:[]};

test("replacing live readings and reconnecting keep each observed event once, without marking it new",()=>{
  const snapshot:Schema["FeedSnapshot"]={...live,type:"snapshot",history_limit:2,history:[event]};
  const feed=receive(empty,snapshot);
  const current=receive(feed,live);
  const replaced=receive({...current,disconnected:true},snapshot);
  expect(replaced.history).toEqual(feed.history);
  expect(replaced.sequence).toBe(1);
  expect(replaced.gap).toBe(true);
  expect(receive(replaced,{...snapshot,scope:"other",history:[]}).history).toEqual([]);
});

test("new detail displaces the oldest summary when history fills",()=>{
  const feed=receive(empty,{...live,type:"snapshot",history_limit:2,history:[event,{...event,id:"s"}]});
  const next=receive(feed,{...event,id:"t",level:"detail",kind:"node"});
  expect(next.history.map(entry=>entry.id)).toEqual(["s","t"]);
  expect(next.gap).toBe(true);
});

test("an active child keeps the originating request active and a later Execute counts separately",()=>{
  const run:Item={id:"r",root:"c",change_id:"c",state:"active",source:"ComfyUI",kind:"run",phase:"Sampler",phase_at:at,accepted_at:at,updated_at:at};
  const scoring:Item={...run,id:"o",source:"Loam",kind:"observation",wait:"samples",phase:"Awaiting sample"};
  const more:Item={...run,id:"r2",root:"r2",source:"Loam",state:"queued",wait:"execution",phase:"Waiting for execution"};
  expect(new Set([run,scoring,more].map(operation)).size).toBe(2);
  expect(stateOf([run,scoring])).toBe("active");
  const stopping:Item={...scoring,state:"stopping",wait:null};
  expect(stateOf([stopping,run])).toBe("active");
  expect(headline([stopping,run])).toBe(run);
  expect(stateOf([stopping,more])).toBe("waiting");
  expect(headline([stopping,more])).toBe(more);
  expect(stateOf([stopping])).toBe("stopping");
  expect(stateOf([{...more,wait:null}])).toBe("waiting");
});
