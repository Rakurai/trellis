import { render } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";
import type { EventStreamLike } from "./api/events";
import type { BranchList, BranchView, OpenCard, StudioView } from "./queries";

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
  default_branch: "main",
  branches: [{ name: "main", origin: null, current: null, has_initial_artifact: false, default: true, integrates: null, actions: ["change", "integrate"], running: false, approvable: false }],
  run: null,
  ...overrides,
});

export const openCard = (overrides: Partial<OpenCard> = {}): OpenCard => ({
  kind: "change",
  change: "Add film grain",
  files: [],
  context: "",
  sample_count: 1,
  questions: [],
  summaries: [],
  controls: {},
  reference: null,
  inputs: {},
  replying: false,
  state: "draft",
  started_at: null,
  refusal: null,
  ...overrides,
});

/** What `GET /api/project/branches/{branch}/card` returns: the branch's open card. */
export const openCardView = (overrides: { open?: OpenCard | null } = {}) => ({
  open: null,
  ...overrides,
});

/** Optimus's Form for a change, as `GET /api/project/branches/{branch}/form` passes it on: one declared file input and the defaults a first change starts from. */
export const changeForm = (overrides: Record<string, unknown> = {}) => ({
  action: "change",
  fields: {},
  defaults: { context: "", sample_count: 2, questions: [{ question_id: "width", text: "How wide is the image?" }], summaries: [], controls: {}, reference: null, inputs: { style: "/refs/style.png" } },
  limits: {},
  inputs: [
    { name: "reference_image", kind: "file", media_types: ["image/png"], required: false },
    { name: "poses", kind: "file", media_types: ["image/png"], multiple: true, required: false },
    { name: "layout", kind: "directory", required: false },
  ],
  row_kinds: [],
  ...overrides,
});

const WORKFLOW = "/projects/portrait/artifacts";
const OUTPUTS = "/projects/portrait/outputs";

/** An Iteration document as the caller contract spells it: finished, one run of one sample and one file `<id>.png`. */
export const iteration = (id: string, overrides: Record<string, unknown> = {}) => ({
  branch: "main",
  context: "",
  questions: [{ question_id: "width", text: "How wide is the image?", kind_id: "width", answer_type: "integer", source: "run", subject_scope: "output", measurement: "width", units: "pixels", bounds: { min: 0 } }],
  summaries: [],
  sample_count: 1,
  inputs: {},
  controls: {},
  id,
  kind: "iteration",
  previous: null,
  state: "finished",
  started_at: "2026-12-28T14:01:00Z",
  ended_at: "2026-12-28T14:01:24Z",
  phase: "recording",
  request: `Change ${id}`,
  reason: null,
  change: { summary: `Edit ${id}`, diff: "- cool\n+ warm" },
  repairs: [],
  artifact: `${WORKFLOW}/${id}/workflow.json`,
  plugin: { plugin: "example-image", revision: "3f9a1c2" },
  runs: [run("r1", id, [{ number: 1, files: [`${id}.png`], settings: { seed: 1 } }], { answers: [{ question: "width", file: `${id}.png`, value: 640 }] })],
  combined: [],
  assessments: [],
  usage: [],
  lesson: `Lesson of ${id}`,
  error: null,
  actions: ["branch", "integrate", "run"],
  ...overrides,
});

/** A run of an iteration; its samples decide the counts unless `overrides` say otherwise. */
export const run = (runId: string, itemId: string, samples: Record<string, unknown>[], overrides: Record<string, unknown> = {}) => ({
  id: runId,
  state: "finished",
  phase: "recording",
  output_dir: `${OUTPUTS}/${itemId}/${runId}`,
  requested: samples.length,
  realized: samples.filter((sample) => (sample.files as string[]).length > 0).length,
  file_count: samples.reduce((count, sample) => count + (sample.files as string[]).length, 0),
  samples,
  answers: [],
  summaries: [],
  usage: [],
  error: null,
  ...overrides,
});

/** Two requested samples: one made an image and a mask, one failed. The observer said no about the image and could not judge the mask. */
export const partialIteration = (id: string, overrides: Record<string, unknown> = {}) =>
  iteration(id, {
    questions: [
      { question_id: "width", text: "How wide is the image?", kind_id: "width", answer_type: "integer", source: "run", subject_scope: "output", units: "pixels" },
      { question_id: "light", text: "Is the lighthouse visible?", kind_id: "visible", answer_type: "boolean", source: "vlm", subject_scope: "output" },
      { question_id: "caption", text: "What does it show?", kind_id: "caption", answer_type: "text", source: "vlm", subject_scope: "output" },
    ],
    sample_count: 2,
    runs: [
      run(
        "r1",
        id,
        [
          { number: 1, files: ["image.png", "mask.png"], settings: { seed: 811 } },
          { number: 2, files: [], settings: { seed: 812 }, error: "Node 7 ran out of memory" },
        ],
        {
          answers: [
            { question: "width", file: "image.png", value: 1024 },
            { question: "width", file: "mask.png", value: 0 },
            { question: "light", file: "image.png", value: false },
            { question: "light", file: "mask.png", unavailable: "Mask" },
            { question: "caption", file: "image.png", value: "" },
          ],
          summaries: [{ summary_id: "median", value: 512, total: 2, available: 2, missing: 0 }],
          limitation: "Only one of two samples finished.",
        },
      ),
    ],
    ...overrides,
  });

/** An exploration whose tries are Iteration documents, in the order Optimus recorded them. */
export const exploration = (id: string, tries: Record<string, unknown>[], overrides: Record<string, unknown> = {}) => ({
  branch: "main",
  context: "",
  questions: [],
  summaries: [],
  sample_count: 1,
  inputs: {},
  controls: {},
  goal: "Widen the image without losing the lighthouse",
  scope: "The upscale stage",
  max_tries: 4,
  conditions: [],
  id,
  kind: "exploration",
  state: "finished",
  started_at: "2026-12-28T14:00:00Z",
  ended_at: "2026-12-28T14:09:00Z",
  phase: "recording",
  assessments: [],
  target: null,
  stop_reason: "The budget was spent",
  start: null,
  baseline: null,
  tries,
  choices: tries.map((member) => member.id),
  selected: null,
  usage: [],
  error: null,
  actions: ["apply", "discard"],
  ...overrides,
});

/** What `GET /api/project/branches/{branch}/history` returns: the page's items newest first. */
export const historyPage = (items: Record<string, unknown>[] = [], next_page: number | null = null, branch = "main") => ({ branch, page: 1, next_page, items });

/** The URL a card names a file by: the studio's file route, with the absolute path Optimus gave. */
export const fileUrl = (item: string, path: string) => `/api/project/items/${item}/file?${new URLSearchParams({ path })}`;

/** The routes every workspace test needs; a test overrides what it is about. */
export const workspaceRoutes = (overrides: Record<string, Handler> = {}): Record<string, Handler> => ({
  "GET /api/studio": () => studioView(),
  "GET /api/project/branches": () => branchList(),
  "GET /api/project/branches/main/card": () => openCardView(),
  "GET /api/project/branches/main/form": () => changeForm(),
  "GET /api/project/branches/main/history": () => historyPage(),
  "GET /api/project/branches/main/thread": () => ({ id: "t1", branch: "main", parent: null, shared: 0, revision: 0, entries: [] }),
  ...overrides,
});

export const branchView = (name: string, overrides: Partial<BranchView> = {}): BranchView => ({
  name,
  origin: null,
  current: null,
  has_initial_artifact: false,
  default: name === "main",
  integrates: null,
  actions: ["change", "integrate"],
  running: false,
  approvable: false,
  ...overrides,
});

/**
 * A branch as `GET /api/project/branches` lists it from Optimus's `status`: where it was made from, its current
 * workflow (an iteration id, or null before it has one) and whether it is the default branch.
 */
export const treeBranch = (name: string, overrides: Record<string, unknown> = {}) => ({
  name,
  origin: null,
  current: null,
  has_initial_artifact: false,
  default: false,
  integrates: null,
  running: false,
  approvable: false,
  approve_failure: null,
  ...overrides,
});

/** The branch list of a project whose default branch is `defaultBranch`, the branches in the order Optimus gave them. */
export const branchTree = (branches: Record<string, unknown>[], defaultBranch: string) => ({ default_branch: defaultBranch, branches, run: null });
