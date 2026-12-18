import { createApiClient } from "../api/client";
import type { EventStreamLike, OpenEventStream } from "../api/events";
import type { components } from "../api/schema";
import { fakeStudio, type FakeEntry } from "../fakeStudio";
import type { IterationRecord, IterationSource } from "../iteration";
import type { ListedProject, ProjectDirectory } from "../projects";
import {
  type Draft,
  approvable,
  changed,
  changesOf,
  directedReply,
  elsewhereChange,
  exampleDraft,
  fingerprint,
  rainDraft,
  rebase,
  scriptedReply,
  type SeedPolicy,
  settle,
} from "./draft";
import { MEASUREMENTS, observationsFor } from "./measurements";
import { pictureById } from "./pictures";
import { acceptanceOf, attemptView, differences, linkOf, recordOf, resultPicture, revisionView, type RunOrigin, type StoredAttempt } from "./results";
import { EXAMPLE_NAME, EXAMPLE_SUMMARY, rainStudy } from "./seed";

type Schemas = components["schemas"];

const STORAGE_KEY = "trellis-demo-session.v2";
const MESSAGES = "/api/project/conversations/integration/messages";
const STARTED_SUMMARY = "Started in this demo · Main empty";
const startedSummary = (revisions: number) => `Started in this demo · Main revision ${revisions}`;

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
  /** The results Main took, in order: revision n is `revisions[n - 1]`. */
  revisions: string[];
  /** The measurements asked for on each result, in the order they were asked. */
  measured: Record<string, string[]>;
  /** What the next run is scripted to do. Demo only: each applies to one run and clears itself. */
  script: Script;
  /** A run that began from a revision Main has since left, until its change is applied again or set aside. */
  overtaken: Overtaken | null;
}

/** A run that began from a revision Main has since left: where it began, where Main is now and the result the run kept. */
interface Overtaken {
  base: number;
  now: number;
  result: string;
}

/** What the next run is scripted to do. */
export interface Script {
  fail: boolean;
  moved: boolean;
}

/** A project's demo-only state before anything has been scripted, measured or overtaken. */
const quiet = (): Pick<DemoProject, "measured" | "script" | "overtaken"> => ({ measured: {}, script: { fail: false, moved: false }, overtaken: null });

/** One result of the open project as Main's strip lists it. */
export interface ResultEntry {
  id: string;
  label: string;
  link: string;
  /** The result's picture, or null for a run that failed. */
  picture: string | null;
  record: IterationRecord;
  /** The Main revision this result made, or null where it made none. */
  revision: number | null;
  /** The run failed: it has no picture. */
  failed: boolean;
  /** The demo made this result itself, as another person's change reaching Main during a run. */
  simulated: boolean;
}

/** What Main holds now, for the working place to show. The same value until Main, a result or the draft changes. */
export interface MainNow {
  revision: number;
  link: string;
  picture: string;
  /** The result the revision came from. */
  source: ResultEntry;
  /** What was changed to make it, in words. */
  context: string[];
  /** The revision this one was made from (its parent), its picture and the result that revision came from, when there is one. */
  parent: { revision: number; picture: string; source: string } | null;
  /** What actually differs between the parent revision and this one. */
  differences: string[];
  /** The draft Main's revision stands for: what the working place edits from. */
  basis: Draft;
  overtaken: Overtaken | null;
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
  projects: [
    { name: EXAMPLE_NAME, example: true, location: rainStudy.location, entries: structuredClone(rainStudy.entries), draft: null, attempts: [], revisions: [rainStudy.attemptId], ...quiet() },
  ],
  open: null,
});

const isStrings = (value: unknown): value is string[] => Array.isArray(value) && value.every((each) => typeof each === "string");

function isDraft(value: unknown): value is Draft {
  return (
    typeof value === "object" &&
    value !== null &&
    "steps" in value &&
    Array.isArray(value.steps) &&
    "roles" in value &&
    Array.isArray(value.roles) &&
    "choices" in value &&
    "sampler" in value &&
    typeof value.sampler === "string" &&
    "tint" in value &&
    typeof value.tint === "boolean" &&
    "drop" in value &&
    isStrings(value.drop) &&
    "without" in value &&
    isStrings(value.without)
  );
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
    Array.isArray(value.entries) &&
    "draft" in value &&
    (value.draft === null || isDraft(value.draft)) &&
    "attempts" in value &&
    Array.isArray(value.attempts) &&
    value.attempts.every(isAttempt) &&
    "revisions" in value &&
    isStrings(value.revisions) &&
    "measured" in value &&
    typeof value.measured === "object" &&
    value.measured !== null &&
    Object.values(value.measured).every(isStrings) &&
    "script" in value &&
    typeof value.script === "object" &&
    value.script !== null &&
    "fail" in value.script &&
    typeof value.script.fail === "boolean" &&
    "moved" in value.script &&
    typeof value.script.moved === "boolean" &&
    "overtaken" in value &&
    (value.overtaken === null || (typeof value.overtaken === "object" && "result" in value.overtaken && typeof value.overtaken.result === "string"))
  );
}

/** The saved session, or the starting examples when nothing saved has the current shape: the demo's own state is only ever this tab's. */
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
  const projects: DemoProject[] = saved.projects;
  const open = "open" in saved && typeof saved.open === "string" && projects.some((project) => project.name === saved.open) ? saved.open : null;
  return { projects, open };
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
  private now: { version: number; value: MainNow | null } | null = null;
  private version = 0;
  private readonly streams = new Set<Map<string, ((event: MessageEvent<string>) => void)[]>>();

  /** For `useSyncExternalStore`: the draft changes whenever the operator edits it, the agent prepares it or another project opens. */
  readonly subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  /** The open project's draft, or null; the same object until it is next edited. */
  readonly draft = (): Draft | null => this.active?.project.draft ?? null;

  readonly api = createApiClient({ fetch: (input, init) => this.handle(input instanceof Request ? input : new Request(input, init)) });

  /**
   * The project event stream the workspace opens, so a change the demo makes on its own reaches what reads it: Main gaining a
   * revision refreshes the sidebar and the acceptance of each result, as the studio's own `main` event does.
   */
  readonly events: OpenEventStream = () => {
    const listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>();
    this.streams.add(listeners);
    const stream: EventStreamLike = {
      addEventListener: (name, listener) => void listeners.set(name, [...(listeners.get(name) ?? []), listener]),
      close: () => void this.streams.delete(listeners),
    };
    return stream;
  };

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
      this.state.projects.push({ name: named, example: false, location: "integration", entries: [], draft: null, attempts: [], revisions: [], ...quiet() });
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

  /** Tries the red tint on the draft, or takes it off again. Nothing is rendered or published. */
  setTint(tint: boolean) {
    this.edit((draft) => ({ ...draft, tint }));
  }

  /** Marks an input for removal, or keeps it after all. The input, its image and what depends on it stay until the change is applied. */
  setRemoval(role: string, removed: boolean) {
    this.edit((draft) => ({ ...draft, drop: removed ? [...new Set([...draft.drop, role])] : draft.drop.filter((each) => each !== role) }));
  }

  /** Sets aside whatever waits to be applied: the draft goes back to what Main holds. */
  discard() {
    const now = this.mainNow();
    if (!now || !this.active) return;
    this.active.project.overtaken = null;
    this.setDraft(structuredClone(now.basis));
  }

  /** Sets what the next run is scripted to do. Demo only. */
  setScript(key: keyof Script, on: boolean) {
    const { active } = this;
    if (!active) return;
    active.project.script = { ...active.project.script, [key]: on };
    this.save();
    this.notify();
  }

  /** What the next run is scripted to do. The same object until it changes. */
  readonly script = (): Script => this.active?.project.script ?? NO_SCRIPT;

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
    const stored: StoredAttempt = { id: this.nextId(active), draft: structuredClone(draft), fingerprint: print, position: active.studio.entries.length };
    active.project.attempts.push(stored);
    this.rebuild(active);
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

  /** What Main holds now, or null while the open project's Main is empty. The same value until something it reads changes. */
  mainNow(): MainNow | null {
    if (this.now?.version !== this.version) this.now = { version: this.version, value: this.readMain() };
    return this.now.value;
  }

  /**
   * Applies what waits on the draft: one simulated render, and on success one new Main revision. Returns the address of the result,
   * or null when nothing waits or the change cannot be applied yet. The run is scripted to fail or to be overtaken once, if asked.
   */
  applyAndRun(): string | null {
    return this.execute("apply");
  }

  /** Runs Main's current settings again: one more result, with its own identity, and one more revision when it succeeds. */
  runAgain(): string | null {
    return this.execute("again");
  }

  /** Whether a measurement can be asked for: the result kept a picture to measure. */
  canMeasure(attemptId: string): boolean {
    const entry = this.active?.results.find((each) => each.id === attemptId);
    return entry !== undefined && entry.record.output.state === "retained";
  }

  /** The measurements already taken of a result, by id. */
  measured(attemptId: string): readonly string[] {
    return this.active?.project.measured[attemptId] ?? NONE_ASKED;
  }

  /** Takes one scripted measurement of a result, once. It adds an observation to the result's assessment and nothing else. */
  measure(attemptId: string, measurement: string) {
    const { active } = this;
    if (!active || !this.canMeasure(attemptId) || !MEASUREMENTS.some((each) => each.id === measurement)) return;
    const asked = active.project.measured[attemptId] ?? [];
    if (asked.includes(measurement)) return;
    active.project.measured = { ...active.project.measured, [attemptId]: [...asked, measurement] };
    this.rebuild(active);
    this.save();
    this.notify();
  }

  prepareExample() {
    this.setDraft(exampleDraft());
  }

  private notify() {
    this.version += 1;
    for (const listener of this.listeners) listener();
  }

  /** Tells the open workspace that Main changed, as the studio's event stream does. */
  private announceMain() {
    for (const listeners of this.streams) for (const listener of listeners.get("main") ?? []) listener(new MessageEvent("main", { data: "{}" }));
  }

  private unusedTitle(): string {
    const taken = new Set(this.state.projects.map((project) => project.name.toLowerCase()));
    for (let number = 1; ; number += 1) {
      const title = number === 1 ? "New project" : `New project ${number}`;
      if (!taken.has(title.toLowerCase())) return title;
    }
  }

  private nextId(held: Held): string {
    return `${projectKey(held.project.name)}-${held.project.attempts.length + 1}`;
  }

  private activate(name: string) {
    const project = this.state.projects.find((candidate) => candidate.name === name);
    if (!project) throw new Error(`The demo has no project called ${name}.`);
    const attempts: Record<string, object> = project.example ? structuredClone(rainStudy.attempts) : {};
    // Main's revisions are rebuilt from the attempts they came from, so a reload keeps each exactly.
    const main: Held["main"] = { revisions: revisionViews(project), reviews: project.example ? { ...rainStudy.main.reviews } : {} };
    const studio = fakeStudio({ project: { name, path: "demo session" }, entries: structuredClone(project.entries), location: project.location, attempts, main });
    const held: Held = { project, studio, attempts, main, records: new Map(), results: [] };
    this.active = held;
    this.rebuild(held);
    // Once Main has a revision the working place edits from it, with nothing waiting.
    if (project.draft === null && project.revisions.length > 0) project.draft = structuredClone(this.readMain()?.basis ?? null);
    this.state.open = name;
    this.save();
    this.notify();
  }

  /** The latest revision Main holds, or null while it is empty. */
  private mainRevision(held: Held): number | null {
    return held.project.revisions.length === 0 ? null : held.project.revisions.length;
  }

  /** The draft a result ran: the example's own for its first result, which was never prepared here. */
  private draftOf(held: Held, id: string): Draft | null {
    return id === rainStudy.attemptId ? rainDraft() : (held.project.attempts.find((each) => each.id === id)?.draft ?? null);
  }

  private readMain(): MainNow | null {
    const { active: held } = this;
    const latest = held ? this.mainRevision(held) : null;
    if (!held || latest === null) return null;
    const sourceId = held.project.revisions[latest - 1] as string;
    const source = held.results.find((each) => each.id === sourceId);
    const basis = this.draftOf(held, sourceId);
    if (!source || source.picture === null || !basis) return null;
    const stored = held.project.attempts.find((each) => each.id === sourceId);
    const run = stored?.run;
    const from = run ? held.results.find((each) => each.id === run.from) : undefined;
    const parentBasis = run ? this.draftOf(held, run.from) : null;
    const nameOf = (pictureId: string) => pictureById(pictureId)?.name ?? pictureId;
    const seeds = from && source ? [from.record, source.record].map((record) => record.settings.find((setting) => setting.name === "seed")?.effective) : [];
    const context =
      latest === 1
        ? [stored ? "The first result chosen as Main" : "The example's first result"]
        : run?.kind === "again"
          ? [`Made from revision ${run.base} by running it again`]
          : [`${run?.kind === "elsewhere" ? "A simulated competing change, made from" : "Changed from"} revision ${run?.base ?? latest - 1}`, ...(run?.change ?? [])];
    return {
      revision: latest,
      link: `/main/revisions/${latest}`,
      picture: source.picture,
      source,
      context,
      parent: run && from?.picture ? { revision: run.base, picture: from.picture, source: from.label } : null,
      differences: [...(parentBasis ? changesOf(parentBasis, basis, nameOf) : []), ...(seeds[0] !== undefined && seeds[1] !== undefined && seeds[0] !== seeds[1] ? [`Seed ${seeds[0]} became ${seeds[1]}`] : [])],
      basis,
      overtaken: held.project.overtaken,
    };
  }

  /** Makes the attempt for a run, kept with the project whatever becomes of it. */
  private store(held: Held, draft: Draft, run: RunOrigin, failed: boolean): StoredAttempt {
    const stored: StoredAttempt = { id: this.nextId(held), draft: structuredClone(draft), fingerprint: fingerprint(draft), position: held.studio.entries.length, run, ...(failed ? { failed } : {}) };
    held.project.attempts.push(stored);
    return stored;
  }

  /** One run on established Main. See `applyAndRun` and `runAgain`. */
  private execute(kind: "apply" | "again"): string | null {
    const { active: held } = this;
    const now = this.readMain();
    if (!held || !now) return null;
    const { project } = held;
    const basis = now.basis;
    const mine = project.draft ?? basis;
    const draft = kind === "apply" ? settle(mine) : structuredClone(basis);
    if (kind === "apply" && (!changed(basis, mine) || !approvable(draft))) return null;
    const nameOf = (pictureId: string) => pictureById(pictureId)?.name ?? pictureId;
    const script = project.script;
    project.script = NO_SCRIPT;
    const sourceId = now.source.id;
    const stored = this.store(held, draft, { kind, base: now.revision, from: sourceId, change: kind === "apply" ? changesOf(basis, mine, nameOf) : [] }, script.fail);
    if (!script.fail && script.moved) {
      // Someone else's change reaches Main while this run is going: the run keeps its result and Main keeps theirs.
      const other = elsewhereChange(basis);
      const theirs = this.store(held, other.draft, { kind: "elsewhere", base: now.revision, from: sourceId, change: [other.words] }, false);
      project.revisions.push(theirs.id);
      project.draft = rebase(basis, mine, other.draft);
      project.overtaken = { base: now.revision, now: now.revision + 1, result: stored.id };
    } else if (!script.fail) {
      project.revisions.push(stored.id);
      project.draft = draft;
      project.overtaken = null;
    }
    this.rebuild(held);
    this.save();
    this.notify();
    if (!script.fail) this.announceMain();
    return linkOf(stored.id);
  }

  /** Brings what the surfaces read in line with the project: its results, their records and reviews, and the revisions Main holds. */
  private rebuild(held: Held) {
    const { project } = held;
    const latest = this.mainRevision(held);
    held.records.clear();
    held.results = [];
    const tagged = (id: string) => {
      const number = project.revisions.indexOf(id) + 1;
      return number === 0 ? null : number;
    };
    if (project.example && rainStudy.iteration.output.state === "retained") {
      const record = { ...rainStudy.iteration, assessment: assessmentOf(project, rainStudy.attemptId) };
      held.records.set(rainStudy.attemptId, record);
      held.results.push({ id: rainStudy.attemptId, label: "Rain study", link: `/results/${rainStudy.attemptId}`, picture: rainStudy.iteration.output.url, record, revision: 1, failed: false, simulated: false });
    }
    for (const stored of project.attempts) {
      const number = held.results.length + 1;
      const parent = stored.run ? (held.results.find((each) => each.id === stored.run?.from)?.record.id ?? null) : null;
      const record = recordOf(stored, number, observationsFor(project.measured[stored.id] ?? []), parent);
      const revision = tagged(stored.id);
      held.attempts[stored.id] = attemptView(stored);
      held.main.reviews[stored.id] = acceptanceOf(stored, revision ?? latest);
      held.records.set(stored.id, record);
      held.results.push({ id: stored.id, label: `Result ${number}`, link: linkOf(stored.id), picture: resultPicture(stored), record, revision, failed: stored.failed === true, simulated: stored.run?.kind === "elsewhere" });
    }
    Object.assign(held.main.revisions, revisionViews(project));
    for (const [number, view] of Object.entries(revisionViews(project))) if (Number(number) > 1) held.studio.main.addRevisionQuietly(Number(number), view);
  }

  /** Accepting makes exactly one revision, from the attempt asked for; a repeat, or any other attempt once Main has one, is refused. */
  private async accept(held: Held, attemptId: string, request: Request): Promise<Response> {
    const stored = held.project.attempts.find((each) => each.id === attemptId);
    const revision = this.mainRevision(held);
    if (revision !== null) return refuse("acceptance_refused", `Main already has revision ${revision}, so this result cannot be accepted.`, 409);
    if (!stored) return held.studio.fetch(request);
    held.main.creates = revisionView(stored, 1);
    const response = await held.studio.fetch(request);
    if (response.ok) {
      held.project.revisions = [stored.id];
      // Main's working place continues from the result chosen, whatever was being prepared beside it.
      held.project.draft = structuredClone(stored.draft);
      this.rebuild(held);
      this.save();
      this.notify();
      this.announceMain();
    }
    return response;
  }

  private save() {
    if (this.active) this.active.project.entries = structuredClone(this.active.studio.entries);
    this.storage.setItem(STORAGE_KEY, JSON.stringify(this.state));
  }

  private studioView(): Schemas["StudioView"] {
    const { active } = this;
    const latest = active ? this.mainRevision(active) : null;
    return {
      project: active
        ? {
            name: active.project.name,
            path: "demo session",
            read_only: false,
            main: latest !== null ? { kind: "revisions", revision_count: latest, latest_revision: latest } : { kind: "empty", revision_count: 0 },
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
      const main = this.mainNow();
      const { project } = active;
      // Once Main has a revision the agent answers about changing it; before, it prepares the first draft from a description that names the images.
      const reply = main && project.draft ? directedReply(said, project.draft, main.revision) : scriptedReply(said);
      active.studio.thread.stream(reply.text);
      active.studio.thread.end("completed");
      // A first draft already open stays as the operator left it.
      if (reply.draft && (main !== null || project.draft?.origin !== "example")) project.draft = reply.draft;
      this.save();
      this.notify();
      return response;
    }
    this.save();
    return response;
  }
}

/** The assessment the example's own record carries, with the measurements asked for on it. */
function assessmentOf(project: DemoProject, id: string): IterationRecord["assessment"] {
  const observations = observationsFor(project.measured[id] ?? []);
  return observations.length === 0 ? { kind: "absent" } : { kind: "observed", observations };
}

/** Each revision Main holds, as the studio serves it, from the results they came from. */
function revisionViews(project: DemoProject): Record<number, object> {
  const views: Record<number, object> = {};
  project.revisions.forEach((id, index) => {
    const number = index + 1;
    const stored = project.attempts.find((each) => each.id === id);
    if (stored) views[number] = revisionView(stored, number);
    else if (id === rainStudy.attemptId) views[number] = rainStudy.main.revisions[1];
  });
  return views;
}

function describe(project: DemoProject): ListedProject {
  return { name: project.name, summary: project.example ? EXAMPLE_SUMMARY : project.revisions.length > 0 ? startedSummary(project.revisions.length) : STARTED_SUMMARY };
}

const NO_RESULTS: ResultEntry[] = [];
const NONE_ASKED: readonly string[] = [];
const NO_SCRIPT: Script = { fail: false, moved: false };

/** A stable, address-safe key for a project's results, so two projects never share a result address. */
function projectKey(name: string): string {
  let value = 0x811c9dc5;
  for (let index = 0; index < name.length; index += 1) value = Math.imul(value ^ name.charCodeAt(index), 0x01000193) >>> 0;
  return `demo-${value.toString(36)}`;
}
