import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import type { components } from "./api/schema";
import { fakeStudio, type FakeForkSeed } from "./fakeStudio";

/*
 * Idle fork views (slice #170, R1, R8, R9, R10, R11). The wire contract these tests fake, which Pydantic owns:
 *   attempt.can_fork       the server's verdict on whether Branch from here is offered
 *   POST /api/project/forks { request_id, attempt_id } -> fork view, the same for a retry of one request id
 *   fork view              { fork_id, title, link: "/forks/<id>", status: "idle", origin: { attempt_id, link },
 *                            proposal_version, outputs, references, prefix }
 *   prefix                 every variant carries the sentence the operator reads in `words`
 * The copy fixed here: the offer reads "Branch from here", the status "Idle", the origin link "Forked from <title of origin>"
 * is the attempt id, an unavailable output "Image unavailable", and a missing slot "Missing" with its reason.
 *
 * Messaging in a fork (slice #184, R1 and R3): the composer is the Integration thread's, sending to
 *   POST /api/project/forks/{fork_id}/messages { text } -> 202 { message_id, reply_id }, 409 reply_in_progress
 *   POST /api/project/forks/{fork_id}/replies/{reply_id}/stop -> 202 { reply_id, state: "stopping" }
 * and the project event stream names the fork in `thread` events: { thread: <fork id>, revision }. The fork's conversation
 * and its versions are refetched on such an event, and the workspace shows the fork's newest version as its proposal.
 */

type Attempt = components["schemas"]["AttemptView"];

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };
const forkId = "f00000000000000000000001";
const otherForkId = "f00000000000000000000002";

const attempt = (over: Partial<Attempt> = {}): Attempt => ({
  attempt_id: "a1",
  state: "complete",
  run_config_version: "v1sha",
  seeds: [1],
  output_count: 1,
  bindings: [],
  progress: null,
  link: "/results/a1",
  failed: false,
  can_fork: true,
  explanation: null,
  error_details: { state: "not_recorded" },
  conversation_position: { kind: "at_revision", revision: 2 },
  result: {
    evaluation_version: "ev-1",
    evidence: { kind: "unrecorded" },
    conversation_position: { kind: "at_revision", revision: 2 },
    slots: [{ slot_id: "output-1", index: 1, status: "scored", scores: { aesthetic: 0.5 }, image: { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" } }],
    verdicts: [],
    qualification: { qualifies: true, reasons: [] },
  },
  ...over,
});

const copied = { kind: "copied", records: 2, words: "The first 2 records of the conversation were copied into this fork." } as const;
const unknown = { kind: "unknown_position", words: "This result did not record where in the conversation it came from, so the fork starts from the beginning." } as const;
const empty = { kind: "empty", words: "This result was made before any message was sent, so the fork starts from the beginning." } as const;
const beyond = { kind: "beyond_log", recorded: 9, held: 4, words: "This result recorded a position beyond the 4 records the conversation holds, so the fork starts from the beginning." } as const;

const seed = (over: Partial<FakeForkSeed> = {}): FakeForkSeed => ({ fork_id: forkId, origin: "a1", title: "Fork of a1", prefix: copied, ...over });

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

function open(path: string, options: Parameters<typeof fakeStudio>[0] = {}) {
  visit(path);
  const studio = fakeStudio({ project: lighthouse, ...options });
  render(<App api={studio.api} events={studio.events.open} />);
  return studio;
}

const workspace = async () => within(await screen.findByRole("main"));

describe("the offer", () => {
  test("a forkable result offers Branch from here", async () => {
    open("/results/a1", { attempts: [attempt()] });
    expect(await screen.findByRole("button", { name: "Branch from here" })).toBeEnabled();
  });

  test("a running attempt offers nothing that runs or forks", async () => {
    open("/results/a1", { attempts: [attempt({ state: "running", can_fork: false, result: null, progress: { completed: 0, total: 1 } })] });
    expect(await screen.findByText("Running")).toBeVisible();
    expect(screen.queryByRole("button", { name: /branch from here/i })).toBeNull();
  });

  test("pressing it lands on the idle fork workspace, and a double press posts one request id and makes one workspace", async () => {
    const studio = open("/results/a1", { attempts: [attempt()] });
    const user = userEvent.setup();

    await user.dblClick(await screen.findByRole("button", { name: "Branch from here" }));

    await waitFor(() => expect(window.location.pathname).toMatch(/^\/forks\/f[0-9a-f]{24}$/));
    expect(new Set(studio.forks.posts.map((post) => post.request_id)).size).toBe(1);
    expect(studio.forks.posts.every((post) => post.attempt_id === "a1")).toBe(true);
    expect(studio.forks.count).toBe(1);
    expect(await (await workspace()).findByText("Idle")).toBeVisible();
  });

  test("a failure shows the studio's words and leaves the button usable, and the retry reuses the request id", async () => {
    const studio = open("/results/a1", { attempts: [attempt()] });
    studio.forks.failNext({ kind: "fork_write_failed", message: "The fork could not be written, so nothing was made. Try again." });
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Branch from here" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The fork could not be written, so nothing was made. Try again.");
    expect(window.location.pathname).toBe("/results/a1");
    expect(screen.getByRole("button", { name: "Branch from here" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Branch from here" }));

    await waitFor(() => expect(window.location.pathname).toMatch(/^\/forks\//));
    expect(studio.forks.posts).toHaveLength(2);
    expect(studio.forks.posts[1]?.request_id).toBe(studio.forks.posts[0]?.request_id);
    expect(studio.forks.count).toBe(1);
  });
});

describe("the workspace", () => {
  const outputs = [
    { state: "available", attempt_id: "a1", slot_id: "output-1", index: 1, image_url: "/api/project/attempts/a1/outputs/output-1/image" },
    { state: "unavailable", attempt_id: "a1", slot_id: "output-2", index: 2 },
    { state: "missing", attempt_id: "a1", slot_id: "output-3", index: 3, status: "missing" },
  ] as const;

  test("it shows the title, Idle, one origin link to the result, the inherited version, outputs and reference bindings", async () => {
    open(`/forks/${forkId}`, {
      forks: [
        seed({
          title: "Fork of a1",
          outputs: [...outputs],
          references: [
            { reference_id: "r1", slot: "Structure", purpose: "pose", state: "available" },
            { reference_id: "r2", slot: "Style", purpose: "palette", state: "unavailable" },
          ],
        }),
      ],
    });
    const main = await workspace();

    expect(await main.findByRole("heading", { name: "Fork of a1" })).toBeVisible();
    expect(main.getByText("Idle")).toBeVisible();
    const origin = main.getAllByRole("link", { name: /Forked from/ });
    expect(origin).toHaveLength(1);
    expect(origin[0]).toHaveAccessibleName("Forked from a1");
    expect(origin[0]).toHaveAttribute("href", "/results/a1");
    expect(await main.findByText("Version 1111111")).toBeVisible();

    expect(main.getByRole("img", { name: "Output 1" })).toHaveAttribute("src", "/api/project/attempts/a1/outputs/output-1/image");
    expect(within(main.getByRole("figure", { name: "Output 2" })).getByText("Image unavailable")).toBeVisible();
    expect(within(main.getByRole("figure", { name: "Output 3" })).getByText(/Missing/)).toBeVisible();

    const bindings = within(main.getByRole("list", { name: "Reference bindings" })).getAllByRole("listitem");
    expect(bindings[0]).toHaveTextContent("Structure");
    expect(bindings[0]).not.toHaveTextContent(/unavailable/i);
    expect(bindings[1]).toHaveTextContent("Style");
    expect(bindings[1]).toHaveTextContent("Reference unavailable");
  });

  test("it offers no approval or run control, and the conversation has the composer a thread has", async () => {
    open(`/forks/${forkId}`, { forks: [seed({ outputs: [...outputs] })] });
    await (await workspace()).findByText("Idle");

    expect(screen.queryByRole("button", { name: /approve|run/i })).toBeNull();
    const conversation = screen.getByRole("complementary", { name: "Conversation" });
    expect(await within(conversation).findByRole("textbox", { name: "Message" })).toBeEnabled();
    expect(within(conversation).getByRole("button", { name: "Send" })).toBeEnabled();
    expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
    expect(within(conversation).queryByText(/messaging.*later/i)).toBeNull();
  });

  test("the conversation shows the copied entries, then the divider with the recorded origin and the copied notice", async () => {
    open(`/forks/${forkId}`, {
      forks: [
        seed({
          entries: [
            { kind: "operator", id: "message-1", text: "Draw a lighthouse", subject: { kind: "integration" }, sent_at: "2026-12-14T12:00:00Z" },
            { kind: "agent", id: "reply-1", message_id: "message-1", text: "Here is a lighthouse.", state: "completed", failure: null, notes: [] },
          ],
        }),
      ],
    });
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });

    expect(await within(conversation).findByText("Draw a lighthouse")).toBeVisible();
    expect(within(conversation).getByText("Here is a lighthouse.")).toBeVisible();
    const divider = within(conversation).getByRole("group", { name: "Fork divider" });
    expect(divider).toHaveTextContent(copied.words);
    expect(within(divider).getByRole("link", { name: /a1/ })).toHaveAttribute("href", "/results/a1");
    const order = [...conversation.querySelectorAll("p, [role=group]")].map((node) => node.textContent ?? "");
    expect(order.findIndex((text) => text.includes("Here is a lighthouse."))).toBeLessThan(order.findIndex((text) => text.includes(copied.words)));
  });

  test.each([
    ["unknown position", unknown],
    ["empty position", empty],
    ["position beyond the log", beyond],
  ])("%s: the divider carries the studio's notice in its own words", async (_name, prefix) => {
    open(`/forks/${forkId}`, { forks: [seed({ prefix })] });
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });

    expect(await within(conversation).findByRole("group", { name: "Fork divider" })).toHaveTextContent(prefix.words);
    expect((await workspace()).getByText(prefix.words)).toBeVisible();
  });

  test("an address that names no fork explains it in the studio's words with a link back to Integration and no empty workspace", async () => {
    open(`/forks/${otherForkId}`, { forks: [seed()] });
    const main = await workspace();

    expect(await main.findByText("This project has no fork at that address.")).toBeVisible();
    expect(main.getByRole("link", { name: "Integration" })).toHaveAttribute("href", "/integration");
    expect(main.queryByText("Idle")).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Conversation" })).toBeNull();
  });
});

describe("location and convergence", () => {
  test("opening a fork records it as the viewed location", async () => {
    const studio = open(`/forks/${forkId}`, { forks: [seed()] });
    await (await workspace()).findByText("Idle");
    await waitFor(() => expect(studio.viewed).toContain(`forks/${forkId}`));
  });

  test("an address that names no fork records no location", async () => {
    const studio = open(`/forks/${otherForkId}`, { forks: [seed()] });
    await (await workspace()).findByText("This project has no fork at that address.");
    expect(studio.viewed).toEqual([]);
  });

  test("the root address redirects to the recorded fork location", async () => {
    open("/", { forks: [seed()], location: `forks/${forkId}` });
    expect(await (await workspace()).findByText("Idle")).toBeVisible();
    await waitFor(() => expect(window.location.pathname).toBe(`/forks/${forkId}`));
  });

  test("after the event stream reconnects the fork's queries refetch, and a fork event does the same", async () => {
    const studio = open(`/forks/${forkId}`, { forks: [seed()] });
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });
    await within(conversation).findByRole("group", { name: "Fork divider" });

    studio.events.drop();
    studio.forks.appendQuietly(forkId, { kind: "operator", id: "message-9", text: "Sent elsewhere", subject: { kind: "integration" }, sent_at: "2026-12-14T12:00:00Z" });
    expect(within(conversation).queryByText("Sent elsewhere")).toBeNull();
    await act(async () => studio.events.reconnect(0));
    expect(await within(conversation).findByText("Sent elsewhere")).toBeVisible();

    studio.forks.appendQuietly(forkId, { kind: "operator", id: "message-10", text: "Announced", subject: { kind: "integration" }, sent_at: "2026-12-14T12:00:00Z" });
    await act(async () => studio.forks.announce(forkId));
    expect(await within(conversation).findByText("Announced")).toBeVisible();
  });
});

describe("messaging in the fork", () => {
  const failure = {
    kind: "runtime_unavailable" as const,
    what_failed: "The Studio Agent is not available, so this message was not answered.",
    what_still_works: "Your conversation and references are kept.",
  };

  async function openFork(options: Parameters<typeof fakeStudio>[0] = {}) {
    const studio = open(`/forks/${forkId}`, { forks: [seed()], entries: [], ...options });
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });
    await within(conversation).findByRole("textbox", { name: "Message" });
    return { studio, conversation, thread: () => studio.forks.thread(forkId) };
  }

  async function send(conversation: HTMLElement, text: string) {
    const user = userEvent.setup();
    await user.type(within(conversation).getByRole("textbox", { name: "Message" }), text);
    await user.click(within(conversation).getByRole("button", { name: "Send" }));
    return user;
  }

  test("a message goes to the fork's thread only, the composer clears and the reply streams in as it grows", async () => {
    const { studio, conversation, thread } = await openFork();

    await send(conversation, "Try red");

    expect(await within(conversation).findByText("Try red")).toBeVisible();
    expect(thread().messages).toEqual(["Try red"]);
    expect(studio.thread.revision).toBe(0);
    expect(within(conversation).getByRole("textbox", { name: "Message" })).toHaveValue("");
    await act(async () => thread().stream("Re"));
    expect(await within(conversation).findByText("Re")).toBeVisible();
    await act(async () => thread().stream("d it is."));
    expect(await within(conversation).findByText("Red it is.")).toBeVisible();
    await act(async () => thread().end("completed"));
    await waitFor(() => expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull());
    expect(within(conversation).getByText("Red it is.")).toBeVisible();
    expect(studio.thread.revision).toBe(0);
  });

  test("a change in the Integration thread leaves the fork's conversation and the draft being typed alone", async () => {
    const { studio, conversation } = await openFork({
      entries: [
        { kind: "operator", id: "message-1", text: "Parent question", subject: { kind: "integration" } },
        { kind: "agent", id: "reply-1", message_id: "message-1", text: "", state: "streaming", failure: null },
      ],
    });
    const user = userEvent.setup();
    await user.type(within(conversation).getByRole("textbox", { name: "Message" }), "half written");

    await act(async () => studio.thread.stream("never reaches the fork"));

    expect(within(conversation).getByRole("textbox", { name: "Message" })).toHaveValue("half written");
    expect(within(conversation).queryByText("Parent question")).toBeNull();
  });

  test("Stop reply stops the fork's reply through the fork's route and the Integration thread is not asked", async () => {
    const { studio, conversation, thread } = await openFork();
    const user = await send(conversation, "Try red");
    await act(async () => thread().stream("Re"));
    await within(conversation).findByText("Re");

    await user.click(within(conversation).getByRole("button", { name: "Stop reply" }));

    await waitFor(() => expect(thread().stops).toEqual(["fork-reply-1"]));
    expect(studio.thread.stops).toEqual([]);
    await act(async () => thread().end("stopped"));
    expect(await within(conversation).findByText("Stopped")).toBeVisible();
    expect(within(conversation).getByText("Re")).toBeVisible();
    expect(within(conversation).getByRole("button", { name: "Send" })).toBeEnabled();
  });

  test("a failed fork reply says what failed and what still works, and the fork can be messaged again", async () => {
    const { conversation, thread } = await openFork();
    await send(conversation, "Try red");
    await act(async () => thread().end("failed", failure));

    expect(await within(conversation).findByText(failure.what_failed)).toBeVisible();
    expect(within(conversation).getByText(failure.what_still_works)).toBeVisible();
    expect(within(conversation).getByRole("textbox", { name: "Message" })).toBeEnabled();
    await send(conversation, "Try blue");
    await waitFor(() => expect(thread().messages).toEqual(["Try red", "Try blue"]));
  });

  test("a version the agent saves in the fork is the fork's newest in the workspace, and its note reads as the studio's own", async () => {
    const { conversation, thread } = await openFork();
    const main = await workspace();
    expect(await main.findByText("Version 1111111")).toBeVisible();
    await send(conversation, "Calm it down");

    await act(async () => {
      thread().draft({});
    });

    expect(await main.findByText("Version 2222222")).toBeVisible();
    expect(await within(conversation).findByText("Drafted version 2222222")).toBeVisible();
    expect(within(conversation).getByText("Not ready")).toBeVisible();
  });

  test("after the event stream drops and returns, the fork's conversation shows the stored state", async () => {
    const { studio, conversation, thread } = await openFork();
    await send(conversation, "Try red");
    await act(async () => thread().stream("Re"));
    await within(conversation).findByText("Re");

    studio.events.drop();
    act(() => {
      thread().stream("d it is.");
      thread().end("completed");
    });
    act(() => studio.events.reconnect(0));

    expect(await within(conversation).findByText("Red it is.")).toBeVisible();
    expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
  });
});
