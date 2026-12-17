import { createApiClient } from "./api/client";
import type { components } from "./api/schema";
import type { EventStreamLike, OpenEventStream } from "./api/events";
import { fakeProposal, type FakeVersionSeed } from "./fakeProposal";

type Schemas = components["schemas"];
type AttemptView = Schemas["AttemptView"];
type ForkView = Schemas["ForkView"];
type ForkEntry = Schemas["ForkThreadView"]["entries"][number];
type Prefix = ForkView["prefix"];

interface Failure {
  kind: string;
  message: string;
}

export interface FakeEntry {
  kind: "operator" | "agent";
  id: string;
  text: string;
  state?: "streaming" | "stopping" | "completed" | "stopped" | "partial" | "failed";
  failure?: { kind: string; what_failed: string; what_still_works: string } | null;
  /** What Trellis recorded about the agent's drafts in this reply. The studio sends an empty list when there are none. */
  notes?: components["schemas"]["AgentEntry"]["notes"];
  subject?: { kind: "integration" };
  message_id?: string;
}

interface FakeReference {
  id: string;
  purpose: string;
  /** Left out, as for a reference stored before roles existed, it reads as `unassigned`. */
  role?: string;
  filename: string;
  media_type: string;
  size_bytes: number;
  added_at: string;
}

const assignableRoles = ["subject", "structure", "pose", "palette", "style", "texture", "other"];

interface Options {
  /** Thread entries the studio already stores, as after reopening the project. */
  entries?: FakeEntry[];
  /** References the studio already stores. */
  references?: FakeReference[];
  /** Proposal versions the studio already stores, oldest first. */
  proposal?: FakeVersionSeed[];
  /** The project the studio already holds when the page loads. */
  project?: { name: string; path: string };
  /** What the studio reports about the recorded or given project that failed to open. */
  openFailure?: Failure;
  /** Retained attempts the studio holds, by attempt id, or as a list. Each is a location, `results/<id>`, while it is held. */
  attempts?: Record<string, object> | AttemptView[];
  /** What the studio lists as savable for each retained attempt, by attempt id. An attempt without an entry answers as the studio does for an unknown one. */
  downloads?: Record<string, object>;
  /** The location the studio has recorded for the project; integration when unset. The root address returns to it. */
  location?: string;
  /** Fork workspaces the studio already stores, as after reopening the project. */
  forks?: FakeForkSeed[];
  /** What Main holds and how accepting answers. Without it Main is empty and no result has an acceptance review. */
  main?: FakeMain;
  /** The project's trusted values: handles already registered, and whether this machine has a credential store. */
  trusted?: { handles?: { handle: string; state?: "resolved" | "unresolved" }[]; storeAvailable?: boolean };
}

/** A fork workspace the studio already stores. */
export interface FakeForkSeed {
  fork_id: string;
  title?: string;
  origin?: string;
  outputs?: ForkView["outputs"];
  references?: ForkView["references"];
  prefix?: Prefix;
  /** The fork's thread: copied entries, then the divider. A divider for the origin is added when the list has none. */
  entries?: ForkEntry[];
  /** The inherited proposal version the fork's line starts at. */
  version?: FakeVersionSeed;
  /** Versions saved on the fork's line after the inherited one, oldest first. */
  laterVersions?: FakeVersionSeed[];
  /** The status sentence the studio sends. The studio, not the client, decides it. */
  status_words?: string;
  /** The fork's record is damaged: the listing names it in these words and every route that addresses it refuses. */
  damaged?: string;
}

type ListedFork = Schemas["ForkList"]["forks"][number];

interface StoredFork extends FakeForkSeed {
  title: string;
  origin: string;
  outputs: ForkView["outputs"];
  references: ForkView["references"];
  prefix: Prefix;
  entries: ForkEntry[];
  proposal: ReturnType<typeof fakeProposal>;
  versionId: string;
  requestId?: string;
  status_words: string;
  /** What the operator sent in this fork, and the replies they asked to stop, as the fork's routes received them. */
  messages: string[];
  stops: string[];
}

const forkRoutes = /^\/api\/project\/forks\/([^/]+)(\/.*)?$/;
const refusal = (kind: Schemas["ErrorKind"], message: string, status: number) =>
  Response.json({ error: { kind, message } } satisfies Schemas["ErrorResponse"], { status });

/**
 * Main acceptance/**
 * Main acceptance (slice #169), faked at the network boundary. The bodies are written loosely here and are the wire
 * contract in `tests/main_support.py`; tighten them to the generated schema once the studio's models exist.
 */
interface FakeMain {
  /** Revision views Main holds, by number. Each is a location, `main/revisions/<n>`, while it is held. */
  revisions?: Record<number, object>;
  /** The acceptance review of each result, by attempt id. A result without one is answered as `attempt_not_found`. */
  reviews?: Record<string, object>;
  /** The revision accepting creates. */
  creates?: object;
  /** Accepting answers this refusal instead of creating the revision. It stays until the test clears it. */
  refuses?: { status: number; kind: string; message: string };
  /** The studio reads Main but a revision record cannot be read. */
  unreadable?: string;
}

type FakeMainSummary =
  | { kind: "empty"; revision_count: 0 }
  | { kind: "revisions"; revision_count: number; latest_revision: number }
  | { kind: "unreadable"; message: string };

/** A project event stream the test controls: it can push events, drop and come back as a browser's does. */
function fakeEventStream() {
  const listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>();
  let connected = false;
  const open: OpenEventStream = () => {
    connected = true;
    const stream: EventStreamLike = {
      addEventListener: (name, listener) => listeners.set(name, [...(listeners.get(name) ?? []), listener]),
      close: () => {
        connected = false;
      },
    };
    return stream;
  };
  const dispatch = (name: string, data: unknown) => {
    for (const listener of listeners.get(name) ?? []) listener(new MessageEvent(name, { data: JSON.stringify(data) }));
  };
  return {
    open,
    /** Delivers a change event while the stream is up. A dropped stream delivers nothing. */
    emit: (name: string, data: unknown) => {
      if (connected) dispatch(name, data);
    },
    drop: () => {
      connected = false;
    },
    /** The browser reconnecting: the studio opens every connection with `ready`. */
    reconnect: (revision: number) => {
      connected = true;
      dispatch("ready", { threads: { integration: revision } });
    },
  };
}

/** Fakes only the network boundary: one studio, at most one open project, and the locations a project has. */
export function fakeStudio(options: Options = {}) {
  const revisions: Record<number, object> = { ...options.main?.revisions };
  const acceptRefusal = { current: options.main?.refuses };
  const mainSummary = (): FakeMainSummary => {
    const numbers = Object.keys(revisions).map(Number);
    if (options.main?.unreadable) return { kind: "unreadable", message: options.main.unreadable };
    return numbers.length === 0
      ? { kind: "empty", revision_count: 0 }
      : { kind: "revisions", revision_count: numbers.length, latest_revision: Math.max(...numbers) };
  };
  let project: { name: string; path: string } | null = options.project ? { ...options.project } : null;
  const withMain = () => (project ? { ...project, read_only: false, main: mainSummary() } : null);
  const reviewed: string[] = [];
  const accepted: { attempt: string; token: unknown }[] = [];
  let openFailure: Failure | null = options.openFailure ?? null;
  const viewed: string[] = [];
  const attempts: Record<string, object> = Array.isArray(options.attempts)
    ? Object.fromEntries(options.attempts.map((attempt) => [attempt.attempt_id, attempt]))
    : (options.attempts ?? {});
  const knownLocation = (location: string) =>
    location === "integration" ||
    (location.startsWith("results/") && location.slice("results/".length) in attempts) ||
    (location.startsWith("main/revisions/") && Number(location.slice("main/revisions/".length)) in revisions) ||
    (location.startsWith("forks/") && forks.has(location.slice("forks/".length)));
  const entries: FakeEntry[] = [...(options.entries ?? [])];
  const references = (options.references ?? []).map((seed) => ({ ...seed, role: seed.role ?? "unassigned" }));
  const stops: string[] = [];
  const roleChanges: { id: string; role: unknown }[] = [];
  const roleRefusal: { current?: string } = {};
  // The fake keeps each value only to let a test see what was sent. No response carries it, as the real server's do not.
  const trustedStates = new Map<string, "resolved" | "unresolved">(
    (options.trusted?.handles ?? []).map((entry) => [entry.handle, entry.state ?? "resolved"]),
  );
  const trustedSent: { handle: string; value: string }[] = [];
  const storeAvailable = options.trusted?.storeAvailable ?? true;
  const proposal = fakeProposal(references, options.proposal);
  const events = fakeEventStream();
  const forks = new Map<string, StoredFork>();
  const forkPosts: { request_id: string; attempt_id: string }[] = [];
  const requests: string[] = [];
  const versionGates = new Map<string, Promise<void>>();
  let forkFailure: Failure | null = null;
  const recordedLocation = options.location ?? "integration";
  const storeFork = (seed: FakeForkSeed, requestId?: string): StoredFork => {
    const origin = seed.origin ?? "a1";
    const prefix = seed.prefix ?? { kind: "empty", words: "This fork starts from the beginning of the conversation." };
    const proposal = fakeProposal(references, [seed.version ?? {}], `/api/project/forks/${seed.fork_id}/proposal`);
    const stored: StoredFork = {
      ...seed,
      title: seed.title ?? `Fork of ${origin.slice(0, 8)}`,
      origin,
      outputs: seed.outputs ?? [],
      references: seed.references ?? [],
      prefix,
      entries: [...(seed.entries ?? [])],
      proposal,
      versionId: "1".repeat(40),
      requestId,
      status_words: seed.status_words ?? "Idle",
      messages: [],
      stops: [],
    };
    for (const later of seed.laterVersions ?? []) proposal.draft(later);
    if (!stored.entries.some((entry) => entry.kind === "fork_divider"))
      stored.entries.push({
        kind: "fork_divider",
        origin: { attempt_id: origin, link: `/results/${origin}` },
        position: { kind: "unknown" },
        prefix,
      });
    forks.set(seed.fork_id, stored);
    return stored;
  };
  for (const seed of options.forks ?? []) storeFork(seed);
  const forkView = (fork: StoredFork): ForkView => ({
    status_words: fork.status_words,
    fork_id: fork.fork_id,
    title: fork.title,
    link: `/forks/${fork.fork_id}`,
    status: "idle",
    origin: { attempt_id: fork.origin, link: `/results/${fork.origin}` },
    proposal_version: fork.versionId,
    outputs: fork.outputs,
    references: fork.references,
    prefix: fork.prefix,
  });
  type ForkAgentEntry = Extract<ForkEntry, { kind: "agent" }>;
  const forkStreaming = (fork: StoredFork) =>
    fork.entries.find((entry): entry is ForkAgentEntry => entry.kind === "agent" && (entry.state === "streaming" || entry.state === "stopping"));
  /** The studio announces a change to a fork's thread under the fork's own identifier, as its event stream does. */
  const announceFork = (fork: StoredFork) => events.emit("thread", { thread: fork.fork_id, revision: fork.entries.length });
  const forkNotFound = () => refusal("fork_not_found", "This project has no fork at that address.", 404);
  const forkResponse = async (path: string, request: Request): Promise<Response | null> => {
    if (path === "/api/project/forks" && request.method === "POST") {
      const body = (await request.json()) as { request_id: string; attempt_id: string };
      forkPosts.push(body);
      if (forkFailure) {
        const { kind, message } = forkFailure;
        forkFailure = null;
        return Response.json({ error: { kind, message } }, { status: 500 });
      }
      const source = attempts[body.attempt_id] as AttemptView | undefined;
      if (!source) return refusal("attempt_not_found", "That result is not recorded.", 404);
      if (source.state === "running") return refusal("fork_source_running", "That attempt is still running, so it has no result to branch from.", 409);
      const existing = [...forks.values()].find((fork) => fork.requestId === body.request_id);
      if (existing) return Response.json(forkView(existing));
      const stored = storeFork(
        {
          fork_id: `f${String(forks.size + 1).padStart(24, "0")}`,
          origin: source.attempt_id,
          outputs: (source.result?.slots ?? []).map((slot) =>
            "image" in slot && slot.image.kind === "available"
              ? { state: "available", attempt_id: source.attempt_id, slot_id: slot.slot_id, index: slot.index, image_url: slot.image.url }
              : { state: "unavailable", attempt_id: source.attempt_id, slot_id: slot.slot_id, index: slot.index },
          ),
        },
        body.request_id,
      );
      return Response.json(forkView(stored));
    }
    if (path === "/api/project/forks" && request.method === "GET")
      return Response.json({
        forks: [...forks.values()].map(
          (fork): ListedFork =>
            fork.damaged !== undefined
              ? { state: "damaged", fork_id: fork.fork_id, words: fork.damaged }
              : { state: "ready", fork_id: fork.fork_id, title: fork.title, link: `/forks/${fork.fork_id}`, status: "idle", status_words: fork.status_words, origin: forkView(fork).origin },
        ),
      });
    const route = path.match(forkRoutes);
    if (!route) return null;
    const fork = forks.get(route[1] ?? "");
    if (!fork) return forkNotFound();
    if (fork.damaged !== undefined) return refusal("fork_damaged", fork.damaged, 500);
    const rest = route[2] ?? "";
    if (rest === "/title" && request.method === "PUT") {
      const { title } = (await request.json()) as { title: string };
      const trimmed = title.trim();
      if (trimmed === "") return refusal("fork_title_invalid", "A fork needs a title with at least one character.", 422);
      fork.title = trimmed;
      events.emit("fork", { fork_id: fork.fork_id });
      return Response.json(forkView(fork));
    }
    if (rest === "/proposal/versions") await versionGates.get(fork.fork_id);
    if (rest === "") return Response.json(forkView(fork));
    if (rest === "/conversation")
      return Response.json({ id: fork.fork_id, title: fork.title, revision: fork.entries.length, entries: fork.entries } satisfies Schemas["ForkThreadView"]);
    if (rest === "/messages" && request.method === "POST") {
      if (forkStreaming(fork))
        return refusal("reply_in_progress", "The Studio Agent is still replying. Wait for it or stop the reply.", 409);
      const { text } = (await request.json()) as { text: string };
      const number = fork.messages.length + 1;
      fork.messages.push(text);
      fork.entries.push({ kind: "operator", id: `fork-message-${number}`, text, subject: { kind: "integration" }, sent_at: "2026-12-15T12:00:00Z" });
      fork.entries.push({ kind: "agent", id: `fork-reply-${number}`, message_id: `fork-message-${number}`, text: "", state: "streaming", failure: null, notes: [] });
      announceFork(fork);
      return Response.json({ message_id: `fork-message-${number}`, reply_id: `fork-reply-${number}` } satisfies Schemas["MessageAccepted"], { status: 202 });
    }
    const forkStop = rest.match(/^\/replies\/([^/]+)\/stop$/);
    if (forkStop && request.method === "POST") {
      fork.stops.push(forkStop[1] ?? "");
      const reply = forkStreaming(fork);
      if (reply) {
        reply.state = "stopping";
        announceFork(fork);
      }
      return Response.json({ reply_id: forkStop[1] ?? "", state: "stopping" } satisfies Schemas["StopAccepted"], { status: 202 });
    }
    return fork.proposal.handle(path, request);
  };
  let revision = entries.length;
  const streaming = () => entries.find((entry) => entry.kind === "agent" && entry.state === "streaming");
  const announce = () => events.emit("thread", { thread: "integration", revision });
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    requests.push(`${request.method} ${path}`);
    if (path === "/api/studio")
      return Response.json({
        project: withMain(),
        location: project ? recordedLocation : null,
        open_failure: openFailure,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/projects/open") {
      const { directory } = (await request.json()) as { directory: string };
      project = { name: directory.split("/").pop() ?? directory, path: directory };
      openFailure = null;
      return Response.json(withMain());
    }
    if (path === "/api/project/location" && request.method === "PUT") {
      const { location } = (await request.json()) as { location: string };
      viewed.push(location);
      if (!knownLocation(location))
        return Response.json(
          { error: { kind: "location_not_found", message: `This project has no location called ${location}.` } },
          { status: 404 },
        );
      return Response.json({ location });
    }
    const acceptance = path.match(/^\/api\/project\/attempts\/([^/]+)\/acceptance$/);
    if (acceptance) {
      const id = acceptance[1] ?? "";
      const review = options.main?.reviews?.[id];
      if (!review)
        return Response.json(
          { error: { kind: "attempt_not_found", message: "There is no attempt with that identifier." } },
          { status: 404 },
        );
      if (request.method === "GET") {
        reviewed.push(id);
        return Response.json(review);
      }
      accepted.push({ attempt: id, token: ((await request.json()) as { review_token: unknown }).review_token });
      if (acceptRefusal.current)
        return Response.json(
          { error: { kind: acceptRefusal.current.kind, message: acceptRefusal.current.message } },
          { status: acceptRefusal.current.status },
        );
      const created = options.main?.creates ?? {};
      revisions[1] = created;
      events.emit("main", { revision_count: 1, latest_revision: 1 });
      return Response.json(created);
    }
    const revisionPath = path.match(/^\/api\/project\/main\/revisions\/([^/]+)$/);
    if (revisionPath) {
      if (options.main?.unreadable)
        return Response.json({ error: { kind: "main_unreadable", message: options.main.unreadable } }, { status: 500 });
      const found = revisions[Number(revisionPath[1])];
      return found
        ? Response.json(found)
        : Response.json(
            { error: { kind: "revision_not_found", message: `Main has no revision ${revisionPath[1] ?? ""}.` } },
            { status: 404 },
          );
    }
    const listed = path.match(/^\/api\/project\/attempts\/([^/]+)\/downloads$/);
    if (listed) {
      const found = options.downloads?.[listed[1] ?? ""];
      return found
        ? Response.json(found)
        : Response.json(
            { error: { kind: "attempt_not_found", message: "There is no attempt with that identifier." } },
            { status: 404 },
          );
    }
    const attempt = path.match(/^\/api\/project\/attempts\/([^/]+)$/);
    if (attempt)
      return (attempt[1] ?? "") in attempts
        ? Response.json(attempts[attempt[1] ?? ""])
        : Response.json(
            { error: { kind: "attempt_not_found", message: "There is no attempt with that identifier." } },
            { status: 404 },
          );
    if (path === "/api/project/conversations/integration")
      return Response.json({
        id: "integration",
        title: "Integration",
        revision,
        entries: entries.map((entry) => (entry.kind === "agent" ? { notes: [], ...entry } : entry)),
      });
    if (path === "/api/project/conversations/integration/messages" && request.method === "POST") {
      if (streaming())
        return Response.json({ error: { kind: "reply_in_progress", message: "A reply is still streaming." } }, { status: 409 });
      const { text } = (await request.json()) as { text: string };
      const number = entries.length / 2 + 1;
      entries.push({ kind: "operator", id: `message-${number}`, text, subject: { kind: "integration" } });
      entries.push({ kind: "agent", id: `reply-${number}`, message_id: `message-${number}`, text: "", state: "streaming", failure: null });
      revision += 2;
      announce();
      return Response.json({ message_id: `message-${number}`, reply_id: `reply-${number}` }, { status: 202 });
    }
    const stop = path.match(/^\/api\/project\/conversations\/integration\/replies\/([^/]+)\/stop$/);
    if (stop && request.method === "POST") {
      stops.push(stop[1] ?? "");
      const reply = streaming();
      if (reply) {
        reply.state = "stopping";
        revision += 1;
        announce();
      }
      return Response.json({ reply_id: stop[1] ?? "", state: "stopping" }, { status: 202 });
    }
    const forked = await forkResponse(path, request);
    if (forked) return forked;
    if (path === "/api/project/trusted")
      return Response.json({
        store_available: storeAvailable,
        handles: [...trustedStates].map(([handle, state]) => ({ handle, state })),
      } satisfies Schemas["TrustedListing"]);
    const trustedHandle = path.match(/^\/api\/project\/trusted\/([^/]+)$/);
    if (trustedHandle && request.method === "PUT") {
      const handle = decodeURIComponent(trustedHandle[1] ?? "");
      const { value } = (await request.json()) as { value: string };
      if (!storeAvailable) return refusal("trusted_store_unavailable", "This machine has no usable credential store, so no value was registered.", 503);
      if (!/^[A-Za-z][A-Za-z0-9_]*$/.test(handle) || value === "")
        return refusal("trusted_entry_invalid", "A handle is letters, digits and underscores starting with a letter, and a value cannot be empty.", 422);
      trustedSent.push({ handle, value });
      const replaced = trustedStates.has(handle);
      trustedStates.set(handle, "resolved");
      return Response.json({ handle, outcome: replaced ? "replaced" : "registered" } satisfies Schemas["TrustedOutcome"]);
    }
    if (trustedHandle && request.method === "DELETE") {
      const handle = decodeURIComponent(trustedHandle[1] ?? "");
      if (!trustedStates.delete(handle)) return refusal("trusted_handle_not_found", `No trusted value is registered as ${handle}.`, 404);
      return Response.json({ handle, outcome: "deleted" } satisfies Schemas["TrustedOutcome"]);
    }
    if (path === "/api/project/references" && request.method === "POST") {
      const form = await request.formData();
      const purpose = String(form.get("purpose") ?? "").trim();
      const file = form.get("file");
      if (!purpose || !(file instanceof Blob))
        return Response.json({ error: { kind: "reference_invalid", message: "A reference needs an image and a purpose." } }, { status: 422 });
      const role = String(form.get("role") ?? "");
      if (!assignableRoles.includes(role))
        return refusal("reference_invalid", `Choose a role for the reference: ${assignableRoles.join(", ")}.`, 422);
      const reference = {
        id: `reference-${references.length + 1}`,
        purpose,
        role,
        filename: file instanceof File ? file.name : "reference.png",
        media_type: file.type || "image/png",
        size_bytes: file.size,
        added_at: "2026-12-14T12:00:00Z",
      };
      references.push(reference);
      return Response.json(reference, { status: 201 });
    }
    const roleRoute = path.match(/^\/api\/project\/references\/([^/]+)\/role$/);
    if (roleRoute && request.method === "PUT") {
      const { role } = (await request.json()) as { role?: unknown };
      roleChanges.push({ id: decodeURIComponent(roleRoute[1] ?? ""), role });
      if (roleRefusal.current) return refusal("reference_unreadable", roleRefusal.current, 500);
      const stored = references.find((item) => item.id === decodeURIComponent(roleRoute[1] ?? ""));
      if (typeof role !== "string" || !assignableRoles.includes(role))
        return refusal("reference_invalid", `Choose a role for the reference: ${assignableRoles.join(", ")}.`, 422);
      if (!stored) return refusal("reference_invalid", "There is no reference with that identity in this project.", 422);
      stored.role = role;
      return Response.json(stored);
    }
    if (path === "/api/project/references") return Response.json({ references });
    if (/^\/api\/project\/references\/[^/]+\/media$/.test(path))
      return new Response(new Uint8Array([137, 80, 78, 71]), { headers: { "content-type": "image/png" } });
    // The run config card of baseline approval reads this; a studio with nothing to approve shows it empty.
    if (path === "/api/project/run-config")
      return Response.json({
        branch: "integration",
        version: "none",
        complete: false,
        problems: [],
        render_count: null,
        can_approve: false,
        attempt_id: null,
        attempts: [],
        can_run_again: false,
      });
    if (path === "/api/project/runs" && request.method === "GET") return Response.json({ runs: [] });
    const handled = await proposal.handle(path, request);
    if (handled) return handled;
    return new Response(null, { status: 404 });
  };
  const control = {
    /** The agent's reply text grows by `text`, as the studio stores and announces it. */
    stream(text: string) {
      const reply = streaming();
      if (!reply) throw new Error("no reply is streaming");
      reply.text += text;
      revision += 1;
      announce();
    },
    /** The reply ends in `state`, as the studio stores and announces it. */
    end(state: "completed" | "stopped" | "failed", failure?: FakeEntry["failure"]) {
      const reply = entries.find((entry) => entry.kind === "agent" && (entry.state === "streaming" || entry.state === "stopping"));
      if (!reply) throw new Error("no reply is in flight");
      reply.state = state;
      reply.failure = failure ?? null;
      revision += 1;
      announce();
    },
    /** Changes made while no client is listening: stored state advances and nothing is announced. */
    endQuietly(state: "completed" | "stopped" | "failed", text: string) {
      const reply = entries.find((entry) => entry.kind === "agent" && entry.state === "streaming");
      if (!reply) throw new Error("no reply is streaming");
      reply.text += text;
      reply.state = state;
      revision += 2;
    },
    get revision() {
      return revision;
    },
    stops,
  };
  const agent = {
    /**
     * The agent drafts a version. The studio stores it as the newest and announces it on the event stream,
     * unless `announce` is false, as when no client was listening.
     */
    draft(seed: FakeVersionSeed = {}, { announce = true }: { announce?: boolean } = {}) {
      const version = proposal.draft(seed);
      if (announce) events.emit("proposal", { newest: version.id });
      return version;
    },
  };
  const forkControl = {
    /** Every fork request the studio received, in order. */
    posts: forkPosts,
    /** How many workspaces the studio stores. */
    get count() {
      return forks.size;
    },
    /** The next fork request fails with the studio's words and makes nothing, as a write failure does. */
    failNext(failure: Failure) {
      forkFailure = failure;
    },
    /** A fork appears in the stored state and is announced, as when another window made it. */
    add(seed: FakeForkSeed) {
      storeFork(seed);
      events.emit("fork", { fork_id: seed.fork_id });
    },
    /** The fork's stored thread gains an entry while no client is listening: nothing is announced. */
    appendQuietly(forkId: string, entry: ForkEntry) {
      const fork = forks.get(forkId);
      if (!fork) throw new Error(`no fork ${forkId}`);
      fork.entries.push(entry);
    },
    /** What a fork's thread received and how the agent answers there, as the studio stores and announces it. */
    thread(forkId: string) {
      const fork = forks.get(forkId);
      if (!fork) throw new Error(`no fork ${forkId}`);
      const reply = () => {
        const found = forkStreaming(fork);
        if (!found) throw new Error("no reply is streaming in the fork");
        return found;
      };
      return {
        messages: fork.messages,
        stops: fork.stops,
        stream(text: string) {
          reply().text += text;
          announceFork(fork);
        },
        end(state: "completed" | "stopped" | "failed", failure?: ForkAgentEntry["failure"]) {
          const found = reply();
          found.state = state;
          found.failure = failure ?? null;
          announceFork(fork);
        },
        /** The agent saves a version on the fork's line, so it is the fork's newest, and the reply notes it. */
        draft(seed: FakeVersionSeed = {}) {
          const version = fork.proposal.draft(seed);
          reply().notes.push({ kind: "draft_saved", version_id: version.id, created: true });
          announceFork(fork);
          return version;
        },
      };
    },
    /** Another window renames the fork: the stored title changes, and the studio announces it unless `announce` is false. */
    renameElsewhere(forkId: string, title: string, { announce = true }: { announce?: boolean } = {}) {
      const fork = forks.get(forkId);
      if (!fork) throw new Error(`no fork ${forkId}`);
      fork.title = title;
      if (announce) events.emit("fork", { fork_id: forkId });
    },
    /** The fork's version list does not answer until the returned function is called. */
    holdVersionList(forkId: string) {
      let release: () => void = () => undefined;
      versionGates.set(forkId, new Promise<void>((resolve) => (release = resolve)));
      return () => {
        versionGates.delete(forkId);
        release();
      };
    },
    /** How many renames the studio received for a fork. */
    renameCount(forkId: string) {
      return requests.filter((line) => line === `PUT /api/project/forks/${forkId}/title`).length;
    },
    /** The studio announces a change to a fork. */
    announce(forkId: string) {
      events.emit("fork", { fork_id: forkId });
    },
  };
  const main = {
    /** Results whose acceptance review the studio answered, in order. */
    reviewed,
    /** Each acceptance the studio received: the result and the review token the operator's action sent. */
    accepted,
    /** Main gains a revision while no client is listening: stored state advances and nothing is announced. */
    addRevisionQuietly(number: number, view: object) {
      revisions[number] = view;
    },
    /** Accepting stops being refused, as when the cause is gone. */
    clearRefusal() {
      acceptRefusal.current = undefined;
    },
  };
  const trusted = {
    /** Each registration the studio received, as the request carried it. */
    sent: trustedSent,
  };
  const referenceControl = {
    /** Each role change the studio received: the reference and the role the request carried. */
    roleChanges,
    /** The role a reference is stored with now, as the studio would list it. */
    storedRole(id: string) {
      return references.find((item) => item.id === id)?.role;
    },
    /** Role changes are refused as unreadable with `message`, and nothing is stored. */
    refuseRoleChanges(message: string) {
      roleRefusal.current = message;
    },
  };
  return {
    api: createApiClient({ baseUrl: "http://studio.test", fetch }),
    viewed,
    trusted,
    thread: control,
    agent,
    events,
    forks: forkControl,
    main,
    references: referenceControl,
    requests,
  };
}
