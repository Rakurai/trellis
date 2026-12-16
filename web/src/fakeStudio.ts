import { createApiClient } from "./api/client";
import type { components } from "./api/schema";
import type { EventStreamLike, OpenEventStream } from "./api/events";
import { fakeProposal, type FakeVersionSeed } from "./fakeProposal";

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
  filename: string;
  media_type: string;
  size_bytes: number;
  added_at: string;
}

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
  /** Retained attempts the studio holds, by attempt id. Each is a location, `results/<id>`, while it is held. */
  attempts?: Record<string, object>;
  /** The location the studio has recorded for the project; integration when unset. */
  location?: string;
  /** What Main holds and how accepting answers. Without it Main is empty and no result has an acceptance review. */
  main?: FakeMain;
}

/**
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
  const refusal = { current: options.main?.refuses };
  const mainSummary = (): FakeMainSummary => {
    const numbers = Object.keys(revisions).map(Number);
    if (options.main?.unreadable) return { kind: "unreadable", message: options.main.unreadable };
    return numbers.length === 0
      ? { kind: "empty", revision_count: 0 }
      : { kind: "revisions", revision_count: numbers.length, latest_revision: Math.max(...numbers) };
  };
  let project: { name: string; path: string } | null = options.project ? { ...options.project } : null;
  const withMain = () => (project ? { ...project, main: mainSummary() } : null);
  const reviewed: string[] = [];
  const accepted: { attempt: string; token: unknown }[] = [];
  let openFailure: Failure | null = options.openFailure ?? null;
  const viewed: string[] = [];
  const attempts = options.attempts ?? {};
  const knownLocation = (location: string) =>
    location === "integration" ||
    (location.startsWith("results/") && location.slice("results/".length) in attempts) ||
    (location.startsWith("main/revisions/") && Number(location.slice("main/revisions/".length)) in revisions);
  const entries: FakeEntry[] = [...(options.entries ?? [])];
  const references: FakeReference[] = [...(options.references ?? [])];
  const stops: string[] = [];
  const proposal = fakeProposal(references, options.proposal);
  const events = fakeEventStream();
  let revision = entries.length;
  const streaming = () => entries.find((entry) => entry.kind === "agent" && entry.state === "streaming");
  const announce = () => events.emit("thread", { thread: "integration", revision });
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project: withMain(),
        location: project ? (options.location ?? "integration") : null,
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
      if (refusal.current)
        return Response.json(
          { error: { kind: refusal.current.kind, message: refusal.current.message } },
          { status: refusal.current.status },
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
    if (path === "/api/project/references" && request.method === "POST") {
      const form = await request.formData();
      const purpose = String(form.get("purpose") ?? "").trim();
      const file = form.get("file");
      if (!purpose || !(file instanceof Blob))
        return Response.json({ error: { kind: "reference_invalid", message: "A reference needs an image and a purpose." } }, { status: 422 });
      const reference = {
        id: `reference-${references.length + 1}`,
        purpose,
        filename: file instanceof File ? file.name : "reference.png",
        media_type: file.type || "image/png",
        size_bytes: file.size,
        added_at: "2026-12-14T12:00:00Z",
      };
      references.push(reference);
      return Response.json(reference, { status: 201 });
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
      refusal.current = undefined;
    },
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), viewed, thread: control, agent, events, main };
}
