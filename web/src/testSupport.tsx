import { render } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";
import type { EventStreamLike } from "./api/events";
import type { BranchList, BranchView, Card, OpenCard, StudioView } from "./queries";

export type Handler = (request: Request) => unknown | Promise<unknown>;

/** A studio that answers each `METHOD /path` with what its handler returns (JSON), or a Response when it needs a status. */
export function fakeStudio(routes: Record<string, Handler>) {
  const calls: string[] = [];
  const fetch = async (input: Request) => {
    const key = `${input.method} ${new URL(input.url).pathname}`;
    calls.push(key);
    const handler = routes[key];
    if (!handler) return new Response(JSON.stringify({ error: { kind: "no_project_open", message: `no route ${key}` } }), { status: 500 });
    const answer = await handler(input);
    return answer instanceof Response ? answer : new Response(JSON.stringify(answer ?? null), { status: input.method === "POST" ? 201 : 200 });
  };
  return { calls, api: createApiClient({ baseUrl: "http://studio.test", fetch: fetch as typeof globalThis.fetch }) };
}

/** The refusal body the studio sends, with its status. */
export const refusal = (status: number, kind: string, message: string) => new Response(JSON.stringify({ error: { kind, message } }), { status });

/** An event stream the test drives. */
export class FakeStream implements EventStreamLike {
  private listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>();
  closed = false;
  addEventListener(name: string, listener: (event: MessageEvent<string>) => void) {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
  }
  close() {
    this.closed = true;
  }
  emit(name: string, data = "{}") {
    this.listeners.get(name)?.forEach((listener) => listener(new MessageEvent(name, { data })));
  }
}

export function renderStudio(routes: Record<string, Handler>, options: { path?: string; stream?: FakeStream } = {}) {
  const studio = fakeStudio(routes);
  window.history.pushState({}, "", options.path ?? "/branch/main");
  const stream = options.stream;
  render(<App api={studio.api} events={stream ? () => stream : null} />);
  return studio;
}

export const project = { name: "lighthouse", path: "/work/lighthouse" };

export const studioView = (overrides: Partial<StudioView> = {}): StudioView => ({
  project,
  open_failure: null,
  suggested_directory: "/work/new-project",
  missing_settings: [],
  ...overrides,
});

export const branchList = (overrides: Partial<BranchList> = {}): BranchList => ({
  branches: [{ name: "main", tip: "a".repeat(40), main: true, integrates: null, running: false, approvable: false }],
  run: null,
  ...overrides,
});

export const card = (overrides: Partial<Card> = {}): Card => ({
  sha: "1".repeat(40),
  parent: null,
  time: "2026-12-01T10:00:00Z",
  title: "Add film grain",
  outcome: "measured",
  request: "Add film grain",
  hypothesis: "Grain makes the render feel photographic.",
  result: "",
  lesson: "",
  metrics: { weighted_blend: 0.5 },
  constraints: {},
  eligible: true,
  abandoned: null,
  outputs: [{ scores: { subject: 0.9 }, checks: [], detections: null, missing_evidence: null, error: null, image: { status: "available", media_type: "image/png", url: "/api/project/cards/1/images/0" } }],
  images_unavailable: null,
  ...overrides,
});

export const openCard = (overrides: Partial<OpenCard> = {}): OpenCard => ({
  kind: "change",
  change: "Add film grain",
  goal: null,
  goal_words: [],
  files: [],
  integrates: null,
  state: "draft",
  started_at: null,
  new_cards: 0,
  error: null,
  ...overrides,
});

export const cardsView = (overrides: { cards?: Card[]; has_older?: boolean; open?: OpenCard | null; last_run?: { stop_reason?: string | null; scoring_error?: string | null } | null } = {}) => ({
  cards: [],
  has_older: false,
  open: null,
  last_run: null,
  ...overrides,
});

/** The routes every workspace test needs; a test overrides what it is about. */
export const workspaceRoutes = (overrides: Record<string, Handler> = {}): Record<string, Handler> => ({
  "GET /api/studio": () => studioView(),
  "GET /api/project/branches": () => branchList(),
  "GET /api/project/branches/main/cards": () => cardsView(),
  "GET /api/project/branches/main/thread": () => ({ id: "t1", branch: "main", parent: null, shared: 0, revision: 0, entries: [] }),
  ...overrides,
});

export const branchView = (name: string, overrides: Partial<BranchView> = {}): BranchView => ({
  name,
  tip: "b".repeat(40),
  main: name === "main",
  integrates: null,
  running: false,
  approvable: false,
  ...overrides,
});
