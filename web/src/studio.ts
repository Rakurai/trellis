// Adapter-owned JSON has arbitrary fields.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = Record<string, any>;
export interface Tab extends Json {
  id:string; title:string; tip:string|null; pending:string|null; draft:Json|null; replying:boolean;
}
export interface Change extends Json {
  id:string; parent:string|null; runs:Json[]; observations:Json[]; combined:Json[]; eligible:boolean;
}
export interface StudioState extends Json {
  project:Json|null; suggested_directory:string; adapters:string[]; description:Json; limits:Json;
  service:boolean; agent:boolean; errors:string[]; tabs:Tab[]; active:string|null;
  changes:Change[]; activity:Json[]; workspaces:Json[];
}
export type StudioProps = {state:StudioState; act:(action:string,args?:Json)=>Promise<void>; busy:boolean};
export const fileUrl = (path:string) => "/api/file?" + new URLSearchParams({path});
export async function request(path:string, body?:Json | FormData) {
  const response = await fetch("/api/"+path, body instanceof FormData ? {method:"POST",body} : body ? {
    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)
  } : {});
  const value = await response.json();
  if (!response.ok) {
    const fields = value.errors ?? [];
    throw Object.assign(new Error(fields.map((f:Json)=>f.field+" · "+f.message).join("\n") || value.detail || response.statusText), {fields});
  }
  return value;
}
