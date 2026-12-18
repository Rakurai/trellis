import { createApiClient } from "../api/client";
import type { components } from "../api/schema";
import { fakeStudio, type FakeEntry } from "../fakeStudio";
import type { IterationSource } from "../iteration";
import type { ListedProject, ProjectDirectory } from "../projects";
import { EXAMPLE_NAME, EXAMPLE_SUMMARY, rainStudy } from "./seed";

type Schemas = components["schemas"];

const STORAGE_KEY = "trellis-demo-session.v1";
const SCRIPTED_REPLY = "Noted. This is a demo session: it keeps your message with this project but cannot draft, run or change a workflow, so nothing was generated.";
const STARTED_SUMMARY = "Started in this demo · Main empty";

interface DemoProject {
  name: string;
  example: boolean;
  /** Where the project was last viewed, so opening it again returns there. */
  location: string;
  entries: FakeEntry[];
}

interface DemoState {
  projects: DemoProject[];
  open: string | null;
}

const refuse = (kind: Schemas["ErrorKind"], message: string, status: number) =>
  Response.json({ error: { kind, message } } satisfies Schemas["ErrorResponse"], { status });

const startingState = (): DemoState => ({
  projects: [{ name: EXAMPLE_NAME, example: true, location: rainStudy.location, entries: structuredClone(rainStudy.entries) }],
  open: null,
});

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
  return { projects: saved.projects, open };
}

/**
 * The demo's studio: named projects, their conversations and the recorded location, kept in the tab's storage and served to the
 * real app through the same network boundary the component tests use. Nothing here is reachable from the regular entry, and
 * nothing leaves the page.
 */
export class DemoSession {
  private state: DemoState;
  private active: { project: DemoProject; studio: ReturnType<typeof fakeStudio> } | null = null;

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
      this.state.projects.push({ name: named, example: false, location: "integration", entries: [] });
      this.activate(named);
      return this.studioView();
    },
    close: async () => {
      this.save();
      this.active = null;
      this.state.open = null;
      this.save();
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
    const viewed = pathname === "/api/project/location" && request.method === "PUT" ? ((await request.clone().json()) as { location: string }).location : null;
    const response = await active.studio.fetch(request);
    if (viewed !== null && response.ok) active.project.location = viewed;
    if (pathname === "/api/project/conversations/integration/messages" && response.status === 202) {
      active.studio.thread.stream(SCRIPTED_REPLY);
      active.studio.thread.end("completed");
    }
    this.save();
    return response;
  }
}

function describe(project: DemoProject): ListedProject {
  return { name: project.name, summary: project.example ? EXAMPLE_SUMMARY : STARTED_SUMMARY };
}
