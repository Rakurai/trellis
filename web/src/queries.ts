import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useApi } from "./api/ApiContext";
import { failureKind, failureMessage, failureOptimus, type OptimusFailure } from "./api/failureMessage";
import type { components } from "./api/schema";

type Schemas = components["schemas"];
export type StudioView = Schemas["StudioView"];
export type BranchList = Schemas["BranchList"];
export type HistoryItem = Schemas["HistoryPage"]["items"][number];
export type IterationDocument = Schemas["Iteration"];
export type ExplorationDocument = Schemas["Exploration"];
export type OpenCard = Schemas["OpenCard"];
/** The whole change draft as a save replaces it (assumed schema name `DraftEdit`). */
export type DraftEdit = Schemas["DraftEdit"];
/** What Optimus answered to a change it did not accept: its code and message, and the request fields it names. */
export type Refusal = NonNullable<OpenCard["refusal"]>;
export type ThreadView = Schemas["ThreadView"];
export type AttachmentView = Schemas["AttachmentView"];

export const studioKey = ["studio"] as const;
export const pluginsKey = ["plugins"] as const;
export const branchesKey = ["branches"] as const;
export const cardsKey = (branch: string) => ["cards", branch] as const;
export const threadKey = (branch: string) => ["thread", branch] as const;

/** A failure in the studio's words; `optimus` is what Optimus's own error document said, when the body had it. */
export class StudioError extends Error {
  readonly optimus: OptimusFailure | null;
  /** The studio's name for the failure (`branch_not_found`), or null when the body had none. */
  readonly kind: string | null;
  constructor(message: string, optimus: OptimusFailure | null = null, kind: string | null = null) {
    super(message);
    this.optimus = optimus;
    this.kind = kind;
  }
}

const failure = (error: unknown, fallback: string) => new StudioError(failureMessage(error, fallback), failureOptimus(error), failureKind(error));

/** The body of a result, or an error carrying the studio's own words for the failure. */
export function unwrap<T>(result: { data?: T; error?: unknown }, fallback: string): T {
  if (result.error !== undefined || result.data === undefined) throw failure(result.error, fallback);
  return result.data;
}

export function useStudio() {
  const api = useApi();
  return useQuery({ queryKey: studioKey, queryFn: async () => unwrap(await api.GET("/api/studio"), "The studio did not answer.") });
}

/** The plugins Optimus can start a project with, read when `enabled`; the first is the default. */
export function usePlugins(enabled: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: pluginsKey,
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/plugins"), "The studio could not list the plugins."),
  });
}

export function useBranches() {
  const api = useApi();
  return useQuery({ queryKey: branchesKey, queryFn: async () => unwrap(await api.GET("/api/project/branches"), "The studio did not list the branches.") });
}

/** The open card of a branch. */
export function useOpenCard(branch: string) {
  const api = useApi();
  const view = useQuery({
    queryKey: cardsKey(branch),
    queryFn: async () =>
      unwrap(await api.GET("/api/project/branches/{branch}/card", { params: { path: { branch } } }), "The studio did not read the open card."),
  });
  return { ...view, open: view.data?.open ?? null };
}

/** A branch's history, page by page from the newest; each page lists its items newest first and an item is kept once. */
export function useHistory(branch: string) {
  const api = useApi();
  const queries = useQueryClient();
  const pages = useInfiniteQuery({
    queryKey: [...cardsKey(branch), "history"] as const,
    initialPageParam: 1,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/project/branches/{branch}/history", { params: { path: { branch }, query: { page: pageParam } } }),
        "The studio did not read the cards.",
      ),
    getNextPageParam: (page) => page.next_page ?? undefined,
  });
  // A branch Optimus no longer knows may be gone from the list: read the list again once, and the page follows it.
  const unknown = pages.error instanceof StudioError && pages.error.kind === "branch_not_found";
  useEffect(() => {
    if (unknown) void queries.invalidateQueries({ queryKey: branchesKey });
  }, [unknown, queries]);
  const fresh = dedupe(pages.data?.pages.flatMap((page) => page.items) ?? []);
  // New activity reloads the loaded pages by number, and the new items push the oldest ones past the last page reloaded.
  // What the reader had loaded below the reloaded items stays, in order, until the pages reach it again.
  const [shown, setShown] = useState<{ branch: string; items: HistoryItem[] }>({ branch, items: [] });
  const before = shown.branch === branch ? shown.items : [];
  const last = fresh.at(-1);
  // Once the loaded pages reach the end of the history nothing older is left to keep, so a discarded item drops out.
  const reachedEnd = pages.data !== undefined && pages.data.pages.at(-1)?.next_page == null;
  const items = last === undefined || before.length === 0 || reachedEnd ? fresh : dedupe([...fresh, ...olderThan(last, before)]);
  if (shown.branch !== branch || items.length !== before.length || items.some((item, at) => item.id !== before[at]?.id)) setShown({ branch, items });
  return { ...pages, items };
}

function dedupe(items: HistoryItem[]): HistoryItem[] {
  const seen = new Set<string>();
  return items.filter((item) => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
}

/** The items of `before` below `last` when it is among them, otherwise all of them. */
function olderThan(last: HistoryItem, before: HistoryItem[]): HistoryItem[] {
  const at = before.findIndex((item) => item.id === last.id);
  return at < 0 ? before : before.slice(at + 1);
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

export type BranchView = BranchList["branches"][number];

/** An input the plugin declares for the action (Optimus `InputDeclaration`); the form offers these names and no others. */
export type DeclaredInput = { name: string; kind: string; media_types?: string[]; multiple?: boolean; required?: boolean; description?: string | null };

/** Optimus's Form for a change on a branch, as `GET /api/project/branches/{branch}/form` passes it on. */
export type ChangeForm = {
  action: string;
  fields: Record<string, unknown>;
  defaults: Record<string, unknown>;
  limits: Record<string, unknown>;
  inputs: DeclaredInput[];
  row_kinds: unknown[];
};

/** The kinds of draft the form is read for: a directed change, an exploration or an integration (the last two submitted to Optimus as optimize). */
export type FormAction = "change" | "explore" | "integrate";

export const formKey = (branch: string, action: FormAction = "change", source: string | null = null) => ["draft-form", branch, action, source] as const;

export const readForm = async (api: ReturnType<typeof useApi>, branch: string, action: FormAction, source: string | null): Promise<ChangeForm> =>
  unwrap(
    await api.GET("/api/project/branches/{branch}/form", { params: { path: { branch }, query: { action, source: source ?? undefined } } }),
    "The studio did not read the form.",
  ) as unknown as ChangeForm;

/** The form of a branch for the action: its defaults, limits, row kinds and declared inputs. */
export function useChangeForm(branch: string, action: FormAction = "change", enabled = true, source: string | null = null) {
  const api = useApi();
  // Card and history updates do not change a draft's field declarations. During acceptance
  // Optimus withdraws the source action, so a second form request would be refused.
  return useQuery({ queryKey: formKey(branch, action, source), enabled, queryFn: () => readForm(api, branch, action, source), staleTime: Infinity, retry: false });
}

/** Reads the form afresh, for the moment a new draft starts from the defaults as Optimus gives them now. */
export function useReadChangeForm(branch: string) {
  const api = useApi();
  const queries = useQueryClient();
  return (action: FormAction = "change", source: string | null = null) =>
    queries.fetchQuery({ queryKey: formKey(branch, action, source), queryFn: () => readForm(api, branch, action, source), staleTime: 0 });
}

/** An iteration or exploration by ID, for a card that shows what it came from. */
export function useItem(identifier: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: ["items", identifier] as const,
    enabled: identifier !== null,
    queryFn: async () => unwrap(await api.GET("/api/project/items/{identifier}", { params: { path: { identifier: identifier ?? "" } } }), "The studio did not read the item."),
  });
}

/** Uploads a file to the branch's attachments; `onUploaded` gets what the studio stored. */
export function useAttach(branch: string, onUploaded: (uploaded: AttachmentView) => void) {
  const api = useApi();
  return useMutation({
    mutationFn: async (file: File) =>
      unwrap(
        await api.POST("/api/project/branches/{branch}/attachments", {
          params: { path: { branch } },
          // The generated body types the file as a string; the form carries the real Blob.
          body: { file: file as unknown as string },
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", file);
            return form;
          },
        }),
        `The studio did not accept ${file.name}.`,
      ),
    onSuccess: onUploaded,
  });
}

/** The short form of a card's commit, as the cards show it. */
export const short = (sha: string) => sha.slice(0, 7);

/** What the file route says about a file whose image failed to load: `missing` when the studio names the failure `output_not_found`, `failed` for any other answer or no answer. */
export async function fileOutcome(url: string): Promise<"missing" | "failed"> {
  try {
    const response = await fetch(url);
    const body: unknown = await response.json().catch(() => null);
    return failureKind(body) === "output_not_found" ? "missing" : "failed";
  } catch {
    return "failed";
  }
}
