import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage, failureOptimus, type OptimusFailure } from "./api/failureMessage";
import type { components } from "./api/schema";

type Schemas = components["schemas"];
export type StudioView = Schemas["StudioView"];
export type BranchList = Schemas["BranchList"];
export type RecordCard = Schemas["RecordCard"];
export type UnreadableRecord = Schemas["UnreadableRecord"];
export type RecordDetail = Schemas["RecordDetail"];
export type ExplorationDetail = Schemas["ExplorationDetail"];
export type OpenCard = Schemas["OpenCard"];
export type Verdict = Schemas["Verdict"];
export type Refusal = Schemas["Refusal"];
export type FileRef = Schemas["FileRef"];
export type ThreadView = Schemas["ThreadView"];
export type AttachmentView = Schemas["AttachmentView"];

/** The branch Main, whose name the server fixes. */
export const MAIN = "main";

export const studioKey = ["studio"] as const;
export const branchesKey = ["branches"] as const;
export const cardsKey = (branch: string) => ["cards", branch] as const;
export const threadKey = (branch: string) => ["thread", branch] as const;

/** A failure in the studio's words; `optimus` is what Optimus's own error document said, when the body had it. */
export class StudioError extends Error {
  readonly optimus: OptimusFailure | null;
  constructor(message: string, optimus: OptimusFailure | null = null) {
    super(message);
    this.optimus = optimus;
  }
}

const failure = (error: unknown, fallback: string) => new StudioError(failureMessage(error, fallback), failureOptimus(error));

/** The body of a result, or an error carrying the studio's own words for the failure. */
export function unwrap<T>(result: { data?: T; error?: unknown }, fallback: string): T {
  if (result.error !== undefined || result.data === undefined) throw failure(result.error, fallback);
  return result.data;
}

export function useStudio() {
  const api = useApi();
  return useQuery({ queryKey: studioKey, queryFn: async () => unwrap(await api.GET("/api/studio"), "The studio did not answer.") });
}

export function useBranches() {
  const api = useApi();
  return useQuery({ queryKey: branchesKey, queryFn: async () => unwrap(await api.GET("/api/project/branches"), "The studio did not list the branches.") });
}

/** The open card and the last run of a branch. */
export function useOpenCard(branch: string) {
  const api = useApi();
  const view = useQuery({
    queryKey: cardsKey(branch),
    queryFn: async () =>
      unwrap(await api.GET("/api/project/branches/{branch}/card", { params: { path: { branch } } }), "The studio did not read the open card."),
  });
  return { ...view, open: view.data?.open ?? null, lastRun: view.data?.last_run ?? null };
}

/** A branch's cards from `clo history`, page by page from the newest; each page is oldest first, older pages go above, and no commit is listed twice. */
export function useRecords(branch: string) {
  const api = useApi();
  const pages = useInfiniteQuery({
    queryKey: [...cardsKey(branch), "records"] as const,
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/project/branches/{branch}/records", { params: { path: { branch }, query: { before: pageParam } } }),
        "The studio did not read the cards.",
      ),
    getNextPageParam: (page) => page.next_before ?? undefined,
  });
  const seen = new Set<string>();
  const distinct = (pages.data ? [...pages.data.pages].reverse().flatMap((page) => page.cards) : []).filter((card) => {
    if (!card.commit) return true;
    if (seen.has(card.commit)) return false;
    seen.add(card.commit);
    return true;
  });
  // One card per exploration: if entries repeat an optimization_id, the latest one stays, at its own position.
  const latest = new Map<string, number>();
  distinct.forEach((card, position) => {
    if (card.status !== "unreadable" && card.optimization_id) latest.set(card.optimization_id, position);
  });
  const cards = distinct.filter((card, position) => card.status === "unreadable" || !card.optimization_id || latest.get(card.optimization_id) === position);
  return { ...pages, cards };
}

/** One card's record, read when its details open. */
export function useRecordDetail(commit: string) {
  const api = useApi();
  return useQuery({
    queryKey: ["record", commit] as const,
    queryFn: async () => unwrap(await api.GET("/api/project/records/{commit}", { params: { path: { commit } } }), "The studio did not read the card."),
  });
}

/** One exploration's record with its tries, read only while `enabled`. */
export function useExploration(optimizationId: string, enabled: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["exploration", optimizationId] as const,
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/api/project/explorations/{optimization_id}", { params: { path: { optimization_id: optimizationId } } }), "The studio did not read the exploration."),
  });
}

export function useThread(branch: string) {
  const api = useApi();
  return useQuery({
    queryKey: threadKey(branch),
    queryFn: async () => unwrap(await api.GET("/api/project/branches/{branch}/thread", { params: { path: { branch } } }), "The studio did not read the conversation."),
  });
}

/** For a result with no body to read (a 202 or 204): throws the studio's own words for a refusal. */
export function ensureOk(result: { error?: unknown }, fallback: string): void {
  if (result.error !== undefined) throw new Error(failureMessage(result.error, fallback));
}

/** What the operator sees for a branch: Main by its proper name, any other by its own. */
export const branchLabel = (name: string) => (name === MAIN ? "Main" : name);
export type BranchView = BranchList["branches"][number];

/** The short form of a card's commit, as the cards show it. */
export const short = (sha: string) => sha.slice(0, 7);
export type Integrates = Schemas["Integrates"];
