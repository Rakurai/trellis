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

/** What Optimus said, as the studio forwards it: the studio's `record_refused` with Optimus's code, category, stage and guidance. */
export const optimusFailure = (overrides: Record<string, string> = {}) => ({
  code: "NOT_A_RECORD",
  category: "refusal",
  stage: "input",
  guidance: "Name a commit Optimus wrote.",
  ...overrides,
});

export const optimusRefusal = (message: string, overrides: Record<string, string> = {}, status = 422) =>
  new Response(JSON.stringify({ error: { kind: "record_refused", message, optimus: optimusFailure(overrides) } }), { status });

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

/** What `GET /api/project/branches/{branch}/card` returns: the branch's open card and what its last run said. */
export const openCardView = (overrides: { open?: OpenCard | null; last_run?: { stop_reason?: string | null; scoring_error?: string | null } | null } = {}) => ({
  open: null,
  last_run: null,
  ...overrides,
});

/** A card of `clo history`; `status: "card"` marks one Trellis could read. */
export const recordCard = (overrides: Record<string, unknown> = {}) => ({
  status: "card",
  kind: "change",
  commit: "1".repeat(40),
  time: "2026-12-21T09:14:40Z",
  branch: "main",
  try_id: "try-3",
  request: "Add film grain",
  counts: { samples_requested: 1, samples_actual: 1, attempts: 1, completed: 1, abandoned: 0 },
  summaries: [{ summary_id: "s-grain", value: 0.5, total: 1, available: 1, missing: 0 }],
  measurement_status: "measured",
  ...overrides,
});

/** What `GET /api/project/branches/{branch}/records` returns: the page's cards oldest first, and where older ones start. */
export const recordsPage = (cards: Record<string, unknown>[] = [], next_before: string | null = null) => ({ cards, next_before });

/** What `GET /api/project/records/{commit}` returns for a change card. */
export const recordDetail = (overrides: Record<string, unknown> = {}) => ({
  kind: "change",
  commit: "1".repeat(40),
  time: "2026-12-21T09:14:40Z",
  branch: "main",
  try_id: "try-3",
  request: { instruction: "Add film grain", context: null },
  hypothesis: null,
  intervention: "Add a grain node after the decoder.",
  outputs: [],
  observations: [],
  summaries: [],
  measurement_status: "measured",
  lesson: "Grain reads as photographic.",
  lesson_absent_reason: null,
  diff: { against: "0".repeat(40), paths: ["workflow.json"], patch: "-seed 1\n+seed 2\n" },
  rubric: { questions: [], summaries: [] },
  ...overrides,
});

/** A try of an exploration as `GET /api/project/explorations/{id}` lists it: a completed member. */
export const tryMember = (overrides: Record<string, unknown> = {}) => ({
  status: "try",
  commit: "5".repeat(40),
  time: "2026-12-21T11:20:00Z",
  try_id: "try-5",
  ordinal: 1,
  request: { instruction: "Shrink the first-stage latent.", context: null },
  hypothesis: "A smaller first-stage latent shortens the run.",
  measurement_status: "measured",
  counts: { samples_requested: 2, samples_actual: 2, attempts: 2, completed: 1, abandoned: 0 },
  ...overrides,
});

/** An abandoned member of an exploration, with the stage and reason Optimus recorded. */
export const abandonedMember = (overrides: Record<string, unknown> = {}) => ({
  status: "abandoned",
  commit: "6".repeat(40),
  time: "2026-12-21T11:41:00Z",
  try_id: "try-6",
  ordinal: 2,
  request: { instruction: "Drop the second stage and upscale the first-stage image.", context: null },
  hypothesis: "Skipping the second stage removes most of the run time.",
  failed_stage: "execution",
  reason: "No attempt produced a runnable candidate within the repair allowance.",
  diagnostic: "Node 14 expected a 1024x1024 latent and received 512x512.",
  lesson: "A first-stage image cannot feed a node that expects the second-stage latent.",
  counts: { samples_requested: 2, samples_actual: 0, attempts: 3, completed: 0, abandoned: 1 },
  ...overrides,
});

/** What `GET /api/project/explorations/{id}` returns: an exploration finished and not yet applied, with three members. */
export const explorationDetail = (overrides: Record<string, unknown> = {}) => ({
  optimization_id: "opt-4",
  state: "finished_unapplied",
  found_via: "branch",
  target: "main",
  reserves_target: true,
  goal: "Cut the execution time and keep a lighthouse visible in every image.",
  target_conditions: [
    { condition_id: "c-duration", type: "mechanical", summary_id: "s-duration-median", comparator: "ge", threshold: 0.25 },
    { condition_id: "c-lighthouse", type: "interpretive", text: "A lighthouse is clearly visible in every image" },
  ],
  budget: 6,
  controls: { sample_count: 2, check_retries: 2, repairs: 2, model_turns: 40 },
  members: [
    tryMember(),
    abandonedMember(),
    tryMember({ commit: "7".repeat(40), try_id: "try-7", ordinal: 3, request: { instruction: "Lower the second-stage step count.", context: null }, hypothesis: null }),
  ],
  end: { commit: "8".repeat(40), time: "2026-12-21T12:05:30Z", stop_reason: "target_met", target_status: "met", counts: { completed: 2, abandoned: 1, budget: 6 } },
  selection: null,
  adoption: null,
  ...overrides,
});

/** The routes every workspace test needs; a test overrides what it is about. */
export const workspaceRoutes = (overrides: Record<string, Handler> = {}): Record<string, Handler> => ({
  "GET /api/studio": () => studioView(),
  "GET /api/project/branches": () => branchList(),
  "GET /api/project/branches/main/card": () => openCardView(),
  "GET /api/project/branches/main/records": () => recordsPage(),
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
