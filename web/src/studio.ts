import type {components,paths} from "./api/schema";
import {parseExact,stringifyExact} from "./numbers";

export type Schema=components["schemas"];
export type Json=Record<string,unknown>;
export type Tab=Schema["Tab"];
export type Change=Schema["ChangeView"];
export type Draft=Schema["Draft"];
export type StudioState=Schema["StudioState"];
export type Upload=Schema["Upload"];
export type Ack=Schema["Ack"];
export type Action=paths["/api/action"]["post"]["requestBody"]["content"]["application/json"];
export type ActionName=Action["action"];
export type Args<A extends ActionName>=Omit<Extract<Action,{action:A}>,"action"|"project">;
export type Act=<A extends ActionName>(action:A,args?:Args<A>)=>Promise<void>;
export type StudioProps = {
  state:StudioState; act:Act; busy:boolean;
  saveDraft:(tab:string,draft:Draft)=>Promise<{draft_id:string;revision:number}>;
};
export const fileUrl=(path:string)=>"/api/file?"+new URLSearchParams({path});
export class StudioFailure extends Error {
  constructor(public readonly fields:Schema["ApiFailure"]["errors"]){
    super(fields.map(f=>f.field==="studio"?f.message:f.field+" · "+f.message).join("\n"));
  }
}
async function request<T>(path:string,init:RequestInit):Promise<T>{
  const response=await fetch("/api/"+path,init);
  if(!response.ok){
    const failure:Schema["ApiFailure"]=await response.json();
    throw new StudioFailure(failure.errors);
  }
  // HTTP responses must match the server's generated schema.
  return parseExact(await response.text(),{largeIntegers:'state'}) as T;
}
export function getState(signal:AbortSignal){
  return request<StudioState>("state",{signal});
}
export function send<A extends ActionName>(project:string|undefined,action:A,args?:Args<A>){
  const target=action==="create"||action==="open_project"?{}:{project};
  return request<Ack>("action",{
    method:"POST",headers:{"Content-Type":"application/json"},
    body:stringifyExact({...args,action,...target})
  });
}
export function upload(file:File){
  const body=new FormData();
  body.append("file",file);
  return request<Upload>("upload",{method:"POST",body});
}
