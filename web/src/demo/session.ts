import { createApiClient } from "../api/client";
import type { components } from "../api/schema";
import { fakeStudio, type FakeEntry } from "../fakeStudio";
import type { IterationSource } from "../iteration";
import type { ListedProject, ProjectDirectory } from "../projects";
import { type Draft, exampleDraft, scriptedReply, type SeedPolicy } from "./draft";
import { EXAMPLE_NAME, EXAMPLE_SUMMARY, rainStudy } from "./seed";

type Schemas = components["schemas"];

const STORAGE_KEY = "trellis-demo-session.v1";
const MESSAGES = "/api/project/conversations/integration/messages";
const STARTED_SUMMARY = "Started in this demo · Main empty";

interface DemoProject {
  name: string;
  example: boolean;
  /** Where the project was last viewed, so opening it again returns there. */
  location: string;
  entries: FakeEntry[];
  /** The workflow draft being prepared on Main, kept as each edit is made. */
  draft: Draft | null;
}

interface DemoState {
  projects: DemoProject[];
  open: string | null;
}

const refuse = (kind: Schemas["ErrorKind"], message: string, status: number) =>
  Response.json({ error: { kind, message } } satisfies Schemas["ErrorResponse"], { status });

const startingState = (): DemoState => ({
  projects: [{ name: EXAMPLE_NAME, example: true, location: rainStudy.location, entries: structuredClone(rainStudy.entries), draft: null }],
  open: null,
});

function isDraft(value: unknown): value is Draft {
  return typeof value === "object" && value !== null && "steps" in value && Array.isArray(value.steps) && "roles" in value && Array.isArray(value.roles) && "choices" in value;
}

function isProject(value: unknown): value is DemoProject {
  return (
    typeof value === "object" &&
    value !== null &&
    "name" in value &&
    typeof value.name === "string" &&
    "example" in value &&
    typeof value.example === "boolean" &&
    "location" in value &&
    typeof value.location === "string" &&
    "entries" in value &&
    Array.isArray(value.entries)
  );
}

/** The saved session, or the starting examples when nothing usable was saved: the demo's own state is only ever this tab's. */
function load(storage: Storage): DemoState {
  const text = storage.getItem(STORAGE_KEY);
  if (text === null) return startingState();
  let saved: unknown;
  try {
    saved = JSON.parse(text);
  } catch {
    return startingState();
  }
  if (typeof saved !== "object" || saved === null || !("projects" in saved) || !Array.isArray(saved.projects) || !saved.projects.every(isProject)) {
    return startingState();
  }
  const open = "open" in saved && typeof saved.open === "string" && saved.projects.some((project) => project.name === saved.open) ? saved.open : null;
  return { projects: saved.projects.map((project) => ({ ...project, draft: isDraft(project.draft) ? project.draft : null })), open };
}

/**
 * The demo's studio: named projects, their conversations and the recorded location, kept in the tab's storage and served to the
 * real app through the same network boundary the component tests use. Nothing here is reachable from the regular entry, and
 * nothing leaves the page.
 */
export class DemoSession {
  private state: DemoState;
  private active: { project: DemoProject; studio: ReturnType<typeof fakeStudio> } | null = null;
  private readonly listeners = new Set<() => void>();

  /** For `useSyncExternalStore`: the draft changes whenever the operator edits it, the agent prepares it or another project opens. */
  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  /** The open project's draft, or null; the same object until it is next edited. */
  readonly draft = (): Draft | null => this.active?.project.draft ?? null;

  readonly api = createApiClient({ fetch: (input, init) => this.handle(input instanceof Request ? input : new Request(input, init)) });

  readonly iterations: IterationSource = {
    read: async (attemptId) => {
      if (this.active?.project.example && attemptId === rainStudy.attemptId) return rainStudy.iteration;
      throw new Error("The demo has no iteration record for this result.");
    },
  };

  readonly directory: ProjectDirectory = {
    list: async () => ({ projects: this.state.projects.map(describe), suggestedTitle: this.unusedTitle() }),
    open: async (name) => {
      this.activate(name);
      return this.studioView();
    },
    create: async (title) => {
      const named = title.trim();
      if (named === "") throw new Error("Give the project a title.");
      if (this.state.projects.some((project) => project.name.toLowerCase() === named.toLowerCase())) {
        throw new Error(`A project called ${named} already exists. Choose another title.`);
      }
      this.state.projects.push({ name: named, example: false, location: "integration", entries: [], draft: null });
      this.activate(named);
      return this.studioView();
    },
    close: async () => {
      this.save();
      this.active = null;
      this.state.open = null;
      this.save();
      this.notify();
      return this.studioView();
    },
  };

  constructor(private readonly storage: Storage) {
    this.state = load(storage);
    if (this.state.open !== null) this.activate(this.state.open);
  }

  /** Back to the starting examples, with no project open. Other storage in the tab is not touched. */
  reset() {
    this.storage.removeItem(STORAGE_KEY);
    this.active = null;
    this.state = startingState();
    this.notify();
  }

  /** Replaces the open project's draft, or removes it, and keeps the change as it is made. */
  setDraft(draft: Draft | null) {
    if (!this.active) return;
    this.active.project.draft = draft;
    this.save();
    this.notify();
  }

  /** Changes the open project's draft. With none, there is nothing to change. */
  edit(change: (draft: Draft) => Draft) {
    const current = this.draft();
    if (current) this.setDraft(change(current));
  }

  choose(role: string, pictureId: string) {
    this.edit((draft) => ({ ...draft, choices: { ...draft.choices, [role]: pictureId } }));
  }

  setGrain(grain: string) {
    this.edit((draft) => ({ ...draft, grain }));
  }

  setSeed(seed: string) {
    this.edit((draft) => ({ ...draft, seed }));
  }

  setSeedPolicy(seedPolicy: SeedPolicy) {
    this.edit((draft) => ({ ...draft, seedPolicy }));
  }

  prepareExample() {
    this.setDraft(exampleDraft());
  }

  private notify() {
    for (const listener of this.listeners) listener();
  }

  private unusedTitle(): string {
    const taken = new Set(this.state.projects.map((project) => project.name.toLowerCase()));
    for (let number = 1; ; number += 1) {
      const title = number === 1 ? "New project" : `New project ${number}`;
      if (!taken.has(title.toLowerCase())) return title;
    }
  }

  private activate(name: string) {
    const project = this.state.projects.find((candidate) => candidate.name === name);
    if (!project) throw new Error(`The demo has no project called ${name}.`);
    const held = project.example ? rainStudy : null;
    this.active = {
      project,
      studio: fakeStudio({
        project: { name, path: "demo session" },
        entries: structuredClone(project.entries),
        location: project.location,
        attempts: held?.attempts,
        main: held?.main,
      }),
    };
    this.state.open = name;
    this.save();
    this.notify();
  }

  private save() {
    if (this.active) this.active.project.entries = structuredClone(this.active.studio.entries);
    this.storage.setItem(STORAGE_KEY, JSON.stringify(this.state));
  }

  private studioView(): Schemas["StudioView"] {
    const { active } = this;
    return {
      project: active
        ? {
            name: active.project.name,
            path: "demo session",
            read_only: false,
            main: active.project.example ? { kind: "revisions", revision_count: 1, latest_revision: 1 } : { kind: "empty", revision_count: 0 },
          }
        : null,
      location: active?.project.location ?? null,
      open_failure: null,
      suggested_directory: "",
    };
  }

  private async handle(request: Request): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/studio") return Response.json(this.studioView());
    const { active } = this;
    if (!active) return refuse("no_project_open", "No project is open in this demo.", 409);
    if (pathname === "/api/project/run-config") return refuse("run_config_missing", "The demo session has no run configuration.", 404);
    if (pathname === "/api/project/references" && request.method === "POST") {
      return refuse("reference_invalid", "References cannot be attached in the demo session.", 422);
    }
    const said = pathname === MESSAGES && request.method === "POST" ? ((await request.clone().json()) as { text: string }).text : null;
    const viewed = pathname === "/api/project/location" && request.method === "PUT" ? ((await request.clone().json()) as { location: string }).location : null;
    const response = await active.studio.fetch(request);
    if (viewed !== null && response.ok) active.project.location = viewed;
    if (said !== null && response.status === 202) {
      const reply = scriptedReply(said);
      active.studio.thread.stream(reply.text);
      active.studio.thread.end("completed");
      // A description that names the images prepares the example draft. One already open stays as the operator left it.
      if (reply.draft && active.project.draft?.origin !== "example") active.project.draft = reply.draft;
      this.save();
      this.notify();
      return response;
    }
    this.save();
    return response;
  }
}

function describe(project: DemoProject): ListedProject {
  return { name: project.name, summary: project.example ? EXAMPLE_SUMMARY : STARTED_SUMMARY };
}
