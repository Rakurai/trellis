import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

type Schemas = components["schemas"];
export type StudioView = Schemas["StudioView"];
export type BranchList = Schemas["BranchList"];
export type Card = Schemas["Card"];
export type CardOutput = Schemas["CardOutput"];
export type OpenCard = Schemas["OpenCard"];
export type ThreadView = Schemas["ThreadView"];
export type AttachmentView = Schemas["AttachmentView"];

/** The branch Main, whose name the server fixes. */
export const MAIN = "main";

export const studioKey = ["studio"] as const;
export const branchesKey = ["branches"] as const;
export const cardsKey = (branch: string) => ["cards", branch] as const;
export const threadKey = (branch: string) => ["thread", branch] as const;

/** The body of a result, or an error carrying the studio's own words for the failure. */
export function unwrap<T>(result: { data?: T; error?: unknown }, fallback: string): T {
  if (result.error !== undefined || result.data === undefined) throw new Error(failureMessage(result.error, fallback));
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

/** A branch's cards oldest to newest, page by page from the newest; `open` and `last_run` come with the newest page. */
export function useCards(branch: string) {
  const api = useApi();
  const pages = useInfiniteQuery({
    queryKey: cardsKey(branch),
    initialPageParam: undefined as string | undefined,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/project/branches/{branch}/cards", { params: { path: { branch }, query: { before: pageParam } } }),
        "The studio did not read the cards.",
      ),
    getNextPageParam: (page) => (page.has_older ? page.cards[0]?.sha : undefined),
  });
  const newest = pages.data?.pages[0];
  return {
    ...pages,
    cards: pages.data ? [...pages.data.pages].reverse().flatMap((page) => page.cards) : [],
    open: newest?.open ?? null,
    lastRun: newest?.last_run ?? null,
  };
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
