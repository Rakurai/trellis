import { createContext, useContext } from "react";
import { QueryClient } from "@tanstack/react-query";
import createClient from "openapi-fetch";
import type { components, paths } from "./api/schema";
import { parseExact, stringifyExact } from "./numbers";

export type Schema = components["schemas"];
export type Json = Record<string, unknown>;
export type Tab = Schema["Tab"];
export type Change = Schema["ChangeView"];
export type Draft = Schema["Draft"];
export type StudioState = Schema["StudioState"];
export type Upload = Schema["Upload"];
export type RecentProject = Schema["RecentProject"];
export type Ack = Schema["Ack"];
export type Action = paths["/api/action"]["post"]["requestBody"]["content"]["application/json"];
export type ActionName = Action["action"];
export type Args<A extends ActionName> = Omit<Extract<Action, { action: A }>, "action" | "project">;
/** The arguments follow the action: omitted only when the action has no required field. */
type Command = {
  [A in ActionName]: Partial<Args<A>> extends Args<A> ? [action: A, args?: Args<A>] : [action: A, args: Args<A>];
}[ActionName];
export type Act = (...command: Command) => Promise<void>;
export type StudioProps = {
  state: StudioState;
  act: Act;
  busy: boolean;
  saveDraft: (tab: string, draft: Draft) => Promise<{ draft_id: string; revision: number }>;
};
export const FileProject = createContext<string | undefined>(undefined);
export function useFileUrl() {
  const project = useContext(FileProject);
  return (path: string, mode?: "poster" | "download" | "still") => {
    if (!project) throw new Error("Open a project before viewing its files.");
    const query = new URLSearchParams({ path, project });
    if (mode === "poster") return "/api/poster?" + query;
    if (mode) query.set(mode, "true");
    return "/api/file?" + query;
  };
}
export type FieldError = Schema["FieldError"];
export class StudioFailure extends Error {
  constructor(public readonly fields: FieldError[]) {
    super(fields.map((f) => (f.field === "studio" ? f.message : f.field + " · " + f.message)).join("\n"));
  }
}
/** Keep unexpected failures visible in the form's request banner. */
export const fieldsOf = (error: unknown): FieldError[] =>
  error instanceof StudioFailure
    ? error.fields
    : [{ field: "request", message: error instanceof Error ? error.message : "The request was refused." }];

const isFieldError = (value: unknown): value is FieldError =>
  typeof value === "object" &&
  value !== null &&
  "field" in value &&
  typeof value.field === "string" &&
  "message" in value &&
  typeof value.message === "string";
const isApiFailure = (value: unknown): value is Schema["ApiFailure"] =>
  typeof value === "object" &&
  value !== null &&
  "errors" in value &&
  Array.isArray(value.errors) &&
  value.errors.every(isFieldError);
/** The server's JSON on an error status; a proxy's or crash's non-JSON body is an unexpected fault. */
function fail(body: unknown, status: number): never {
  if (isApiFailure(body) && body.errors.length) throw new StudioFailure(body.errors);
  if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string")
    throw new Error(body.detail);
  throw new Error(`The studio could not do that (HTTP ${status}).`);
}
function errorBody(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}
/** The one typed decode boundary: exact-number text from the server, which the generated schema describes. */
const decode = <T>(text: string): T => parseExact(text, { largeIntegers: "state" }) as T;
const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  fetch: (request) => globalThis.fetch(request),
  bodySerializer: (body) => stringifyExact(body),
});
function done<T>(result: { data?: string; error?: unknown; response: Response }): T {
  if (result.error !== undefined) return fail(result.error, result.response.status);
  if (result.data === undefined) throw new Error("The studio sent an empty reply.");
  return decode<T>(result.data);
}
export async function getState(signal: AbortSignal) {
  return done<StudioState>(await api.GET("/api/state", { signal, parseAs: "text" }));
}
export async function getScalars(project: string, change: string, signal?: AbortSignal) {
  return done<Schema["ScalarFields"]>(
    await api.GET("/api/scalars", { params: { query: { project, change } }, signal, parseAs: "text" }),
  );
}
export async function send(project: string | undefined, ...[action, args]: Command) {
  const target = action === "create" || action === "open_project" || action === "forget_recent" ? {} : { project };
  // Spreading the command tuple loses its correlation with the action discriminator.
  const body = { ...args, action, ...target } as Action;
  return done<Ack>(await api.POST("/api/action", { body, parseAs: "text" }));
}
/** The subdirectories of a local directory for the project chooser; an empty path starts where projects usually live. */
export async function listDirectories(path: string, signal: AbortSignal) {
  return done<Schema["Directories"]>(
    await api.GET("/api/directories", { params: { query: { path } }, signal, parseAs: "text" }),
  );
}
/** The workflow files and folders under a server folder; an empty path lists the configured workflow root. */
export async function listWorkflows(path: string, signal: AbortSignal) {
  return done<Schema["WorkflowListing"]>(
    await api.GET("/api/workflows", { params: { query: { path } }, signal, parseAs: "text" }),
  );
}
export async function projectUploads(project: string, signal: AbortSignal) {
  return done<Upload[]>(await api.GET("/api/uploads", {params:{query:{project}},signal,parseAs:"text"}));
}
/** Upload a file into a project. The generated body type calls the file a string, so this posts the form natively. */
export async function upload(file: File, project: string | undefined) {
  if (project === undefined)
    throw new StudioFailure([{ field: "project", message: "Open a project before uploading a file." }]);
  const large = file.size > 64 * 1024 * 1024;
  const url = large ? "/api/upload-still?" + new URLSearchParams({ project, name: file.name }) : "/api/upload";
  const body = large ? file : new FormData();
  if (body instanceof FormData) {
    body.append("file", file);
    body.append("project", project);
  }
  const response = await fetch(url, { method: "POST", body });
  const text = await response.text();
  if (!response.ok) return fail(errorBody(text), response.status);
  return decode<Upload>(text);
}

/** Loopback remains available without internet connectivity. Never replay a command. */
export const studioQueries = () => {
  const client = new QueryClient({
    defaultOptions: {
      queries: { networkMode: "always", retry: false },
      mutations: { networkMode: "always", retry: false },
    },
  });
  // Deep sharing turns JSON.rawJSON integers into ordinary objects on refresh.
  client.setQueryDefaults(["state"], { structuralSharing: false });
  return client;
};

export async function importInput(query: { project: string; path: string }) {
  return done<Upload>(await api.POST("/api/import-input", { params: { query }, parseAs: "text" }));
}

export async function inspectMedia(project: string, path: string, signal?: AbortSignal) {
  return done<Schema["MediaFacts"]>(
    await api.GET("/api/media", { params: { query: { project, path } }, signal, parseAs: "text" }),
  );
}
