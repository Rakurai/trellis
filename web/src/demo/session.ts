import { createApiClient } from "../api/client";
import type { components } from "../api/schema";
import { fakeStudio, type FakeEntry } from "../fakeStudio";
import type { IterationRecord, IterationSource } from "../iteration";
import type { ListedProject, ProjectDirectory } from "../projects";
import { DEFAULT_SAMPLER, type Draft, exampleDraft, fingerprint, approvable, scriptedReply, type SeedPolicy } from "./draft";
import { acceptanceOf, attemptView, differences, linkOf, recordOf, resultPicture, revisionView, type StoredAttempt } from "./results";
import { EXAMPLE_NAME, EXAMPLE_SUMMARY, rainStudy } from "./seed";

type Schemas = components["schemas"];

const STORAGE_KEY = "trellis-demo-session.v1";
const MESSAGES = "/api/project/conversations/integration/messages";
const STARTED_SUMMARY = "Started in this demo · Main empty";
const STARTED_ACCEPTED_SUMMARY = "Started in this demo · Main revision 1";

interface DemoProject {
  name: string;
  example: boolean;
  /** Where the project was last viewed, so opening it again returns there. */
  location: string;
  entries: FakeEntry[];
  /** The workflow draft being prepared on Main, kept as each edit is made. */
  draft: Draft | null;
  /** The drafts approved here, oldest first. Each is one simulated execution with one output. */
  attempts: StoredAttempt[];
  /** The approved attempt Main's first revision was accepted from, or null while Main is empty. */
  accepted: string | null;
}

/** One result of the open project as Main's strip lists it. */
export interface ResultEntry {
  id: string;
  label: string;
  link: string;
  picture: string;
  record: IterationRecord;
  /** Whether Main's revision came from this result. */
  accepted: boolean;
}

export interface Comparison {
  earlier: ResultEntry;
  latest: ResultEntry;
  differences: string[];
}

/** What the open project's studio serves, kept alongside it so an approval or an acceptance reaches the surfaces that read it. */
interface Held {
  project: DemoProject;
  studio: ReturnType<typeof fakeStudio>;
  attempts: Record<string, object>;
  main: { revisions: Record<number, object>; reviews: Record<string, object>; creates?: object };
  records: Map<string, IterationRecord>;
  results: ResultEntry[];
}

interface DemoState {
  projects: DemoProject[];
  open: string | null;
}

const refuse = (kind: Schemas["ErrorKind"], message: string, status: number) =>
  Response.json({ error: { kind, message } } satisfies Schemas["ErrorResponse"], { status });

const startingState = (): DemoState => ({
  projects: [{ name: EXAMPLE_NAME, example: true, location: rainStudy.location, entries: structuredClone(rainStudy.entries), draft: null, attempts: [], accepted: null }],
  open: null,
});

function isDraft(value: unknown): value is Draft {
  return typeof value === "object" && value !== null && "steps" in value && Array.isArray(value.steps) && "roles" in value && Array.isArray(value.roles) && "choices" in value;
}

function isAttempt(value: unknown): value is StoredAttempt {
  return (
    typeof value === "object" &&
    value !== null &&
    "id" in value &&
    typeof value.id === "string" &&
    "draft" in value &&
    isDraft(value.draft) &&
    "fingerprint" in value &&
    typeof value.fingerprint === "string" &&
    "position" in value &&
    typeof value.position === "number"
  );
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
  return {
    projects: saved.projects.map((project) => ({
      ...project,
      draft: isDraft(project.draft) ? { ...project.draft, sampler: typeof project.draft.sampler === "string" ? project.draft.sampler : DEFAULT_SAMPLER } : null,
      attempts: Array.isArray(project.attempts) ? project.attempts.filter(isAttempt) : [],
      accepted: typeof project.accepted === "string" ? project.accepted : null,
    })),
    open,
  };
}

/**
 * The demo's studio: named projects, their conversations and the recorded location, kept in the tab's storage and served to the
 * real app through the same network boundary the component tests use. Nothing here is reachable from the regular entry, and
 * nothing leaves the page.
 */
export class DemoSession {
  private state: DemoState;
  private active: Held | null = null;
  private readonly listeners = new Set<() => void>();
  private compared: { results: ResultEntry[]; value: Comparison | null } | null = null;

  /** For `useSyncExternalStore`: the draft changes whenever the operator edits it, the agent prepares it or another project opens. */
  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  /** The open project's draft, or null; the same object until it is next edited. */
  readonly draft = (): Draft | null => this.active?.project.draft ?? null;

  readonly api = createApiClient({ fetch: (input, init) => this.handle(input instanceof Request ? input : new Request(input, init)) });

  /** Every result of the open project, oldest first; the same array until a result is added or accepted. */
  readonly results = (): ResultEntry[] => this.active?.results ?? NO_RESULTS;

  readonly iterations: IterationSource = {
    read: async (attemptId) => {
      const record = this.active?.records.get(attemptId);
      if (record) return record;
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
      this.state.projects.push({ name: named, example: false, location: "integration", entries: [], draft: null, attempts: [], accepted: null });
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

  setSampler(sampler: string) {
    this.edit((draft) => ({ ...draft, sampler }));
  }

  /**
   * Approves the open draft as one simulated execution and returns the address of its result. A draft that cannot be approved
   * returns null. A draft already approved as it stands is the same request: it returns the result it made, and adds nothing.
   */
  approve(): string | null {
    const { active } = this;
    const draft = this.draft();
    if (!active || !draft || !approvable(draft)) return null;
    const print = fingerprint(draft);
    const known = active.project.attempts.find((each) => each.fingerprint === print);
    if (known) return linkOf(known.id);
    const stored: StoredAttempt = { id: `${projectKey(active.project.name)}-${active.project.attempts.length + 1}`, draft: structuredClone(draft), fingerprint: print, position: active.studio.entries.length };
    active.project.attempts.push(stored);
    this.register(active, stored);
    this.save();
    this.notify();
    return linkOf(stored.id);
  }

  /** The result the open draft was approved as, if it has been, with the draft exactly as it stands. */
  approvedAs(): ResultEntry | null {
    const draft = this.draft();
    const { active } = this;
    if (!active || !draft) return null;
    const print = fingerprint(draft);
    const known = active.project.attempts.find((each) => each.fingerprint === print);
    return known ? (active.results.find((each) => each.id === known.id) ?? null) : null;
  }

  /** What differs between the result before the latest and the latest result, or null with fewer than two. The same value until the results change. */
  comparison(): Comparison | null {
    const results = this.results();
    if (this.compared?.results !== results) {
      const latest = results[results.length - 1];
      const earlier = results[results.length - 2];
      this.compared = { results, value: latest && earlier ? { earlier, latest, differences: differences(earlier.record, latest.record) } : null };
    }
    return this.compared.value;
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
    const attempts: Record<string, object> = project.example ? structuredClone(rainStudy.attempts) : {};
    const main: Held["main"] = project.example ? { revisions: { ...rainStudy.main.revisions }, reviews: { ...rainStudy.main.reviews } } : { revisions: {}, reviews: {} };
    // Main's revision is rebuilt from the attempt it was accepted from, so a reload keeps it exactly.
    const accepted = project.attempts.find((each) => each.id === project.accepted);
    if (accepted) main.revisions[1] = revisionView(accepted, 1);
    const studio = fakeStudio({ project: { name, path: "demo session" }, entries: structuredClone(project.entries), location: project.location, attempts, main });
    const records = new Map<string, IterationRecord>(project.example ? [[rainStudy.attemptId, rainStudy.iteration]] : []);
    const rain: ResultEntry[] =
      project.example && rainStudy.iteration.output.state === "retained"
        ? [{ id: rainStudy.attemptId, label: "Rain study", link: `/results/${rainStudy.attemptId}`, picture: rainStudy.iteration.output.url, record: rainStudy.iteration, accepted: true }]
        : [];
    const held: Held = { project, studio, attempts, main, records, results: rain };
    this.active = held;
    for (const stored of project.attempts) this.register(held, stored);
    this.state.open = name;
    this.save();
    this.notify();
  }

  /** The latest revision Main holds, or null while it is empty. The example already holds one. */
  private mainRevision(held: Held): number | null {
    return held.project.example || held.project.accepted !== null ? 1 : null;
  }

  /** Serves an approved attempt through the result, card, acceptance and revision surfaces and lists it as a result. */
  private register(held: Held, stored: StoredAttempt) {
    const number = held.results.length + 1;
    const record = recordOf(stored, number);
    held.attempts[stored.id] = attemptView(stored);
    held.main.reviews[stored.id] = acceptanceOf(stored, this.mainRevision(held));
    held.records.set(stored.id, record);
    held.results = [...held.results, { id: stored.id, label: `Result ${number}`, link: linkOf(stored.id), picture: resultPicture(stored), record, accepted: held.project.accepted === stored.id }];
  }

  /** Accepting makes exactly one revision, from the attempt asked for; a repeat, or any other attempt once Main has one, is refused. */
  private async accept(held: Held, attemptId: string, request: Request): Promise<Response> {
    const stored = held.project.attempts.find((each) => each.id === attemptId);
    if (this.mainRevision(held) !== null) return refuse("acceptance_refused", "Main already has revision 1, so this result cannot be accepted.", 409);
    if (!stored) return held.studio.fetch(request);
    held.main.creates = revisionView(stored, 1);
    const response = await held.studio.fetch(request);
    if (response.ok) {
      held.project.accepted = stored.id;
      for (const each of held.project.attempts) held.main.reviews[each.id] = acceptanceOf(each, 1);
      held.results = held.results.map((each) => ({ ...each, accepted: each.id === stored.id }));
      this.save();
      this.notify();
    }
    return response;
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
            main: this.mainRevision(active) !== null ? { kind: "revisions", revision_count: 1, latest_revision: 1 } : { kind: "empty", revision_count: 0 },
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
    const accepting = request.method === "POST" ? /^\/api\/project\/attempts\/([^/]+)\/acceptance$/.exec(pathname)?.[1] : undefined;
    if (accepting !== undefined) return this.accept(active, decodeURIComponent(accepting), request);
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
  return { name: project.name, summary: project.example ? EXAMPLE_SUMMARY : project.accepted !== null ? STARTED_ACCEPTED_SUMMARY : STARTED_SUMMARY };
}

const NO_RESULTS: ResultEntry[] = [];

/** A stable, address-safe key for a project's results, so two projects never share a result address. */
function projectKey(name: string): string {
  let value = 0x811c9dc5;
  for (let index = 0; index < name.length; index += 1) value = Math.imul(value ^ name.charCodeAt(index), 0x01000193) >>> 0;
  return `demo-${value.toString(36)}`;
}
