import { expect, test } from "vitest";
import { empty, operation, receive, stateOf, type Item } from "./activity";
import type { Schema } from "./studio";

const at="2026-03-01T13:00:00Z";
const event:Schema["Event"]={type:"event",id:"r",root:"c",change_id:"c",source:"Loam",at,kind:"failed",label:"Failed",level:"summary"};
const live:Schema["FeedActivity"]={type:"activity",scope:"p",loam:"live",gap:false,items:[]};

test("replacing live readings and reconnecting keep each observed event once, without marking it new",()=>{
  const snapshot:Schema["FeedSnapshot"]={...live,type:"snapshot",history:[event]};
  const feed=receive(empty,snapshot);
  const current=receive(feed,live);
  const replaced=receive({...current,disconnected:true},snapshot);
  expect(replaced.history).toEqual(feed.history);
  expect(replaced.sequence).toBe(1);
  expect(replaced.gap).toBe(true);
  expect(receive(replaced,{...snapshot,scope:"other",history:[]}).history).toEqual([]);
});

test("a burst of detail evicts detail before an earlier failure",()=>{
  let feed=receive(empty,event);
  for(let i=0;i<2010;i++)feed=receive(feed,{...event,id:String(i),level:"detail",kind:"node"});
  expect(feed.history.length).toBe(2000);
  expect(feed.history[0]?.kind).toBe("failed");
  expect(feed.history.at(-1)?.id).toBe("2009");
  expect(feed.gap).toBe(true);
});

test("an active child keeps the originating request active and a later Execute counts separately",()=>{
  const run:Item={id:"r",root:"c",change_id:"c",state:"active",source:"ComfyUI",kind:"run",phase:"Sampler",phase_at:at,accepted_at:at,updated_at:at};
  const scoring:Item={...run,id:"o",source:"Loam",kind:"observation",wait:"samples",phase:"Awaiting sample"};
  const more:Item={...run,id:"r2",root:"r2",source:"Loam",state:"queued",wait:"execution",phase:"Waiting for execution"};
  expect(new Set([run,scoring,more].map(operation)).size).toBe(2);
  expect(stateOf([run,scoring])).toBe("active");
  expect(stateOf([more])).toBe("waiting");
});
