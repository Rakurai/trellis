import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio, type FakeForkSeed } from "./fakeStudio";

/*
 * Listing and renaming forks (slice #198, R1, R2, R3, R5). The wire contract these tests fake, which Pydantic owns:
 *   GET /api/project/forks             { forks: [ready | damaged] }, in the order the studio decides
 *     ready                            { state: "ready", fork_id, title, link: "/forks/<id>", status, status_words, origin: { attempt_id, link } }
 *     damaged                          { state: "damaged", fork_id, words }
 *   PUT /api/project/forks/{id}/title  { title } -> the fork view with the new title, or 422 fork_title_invalid in the studio's words
 *   fork view                          gains status_words, the sentence the studio shows for the status
 *   `fork` event                       { fork_id }: sent when a fork is made or renamed, and every fork query then refetches
 * The copy fixed here: the sidebar's forks are a list named "Forks" under the Integration entry, each a link that holds
 * the title, "From result <first 8 characters of the attempt id>" and the studio's status words, and a damaged fork is a
 * list item that holds the studio's words and is no link. In a fork's header, "Rename fork" opens a textbox named
 * "Fork title" with "Save title" and "Cancel"; Enter saves and Escape cancels.
 */

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };
const forkId = "f00000000000000000000001";
const otherForkId = "f00000000000000000000002";

const seed = (over: Partial<FakeForkSeed> = {}): FakeForkSeed => ({ fork_id: forkId, origin: "a1", title: "Warmer palette", ...over });

function open(path: string, options: Parameters<typeof fakeStudio>[0] = {}) {
  window.history.replaceState(null, "", path);
  const studio = fakeStudio({ project: lighthouse, ...options });
  render(<App api={studio.api} events={studio.events.open} />);
  return studio;
}

const sidebar = async () => within(await screen.findByRole("navigation", { name: "Project sidebar" }));
const forkList = async () => within(await (await sidebar()).findByRole("list", { name: "Forks" }));

describe("the sidebar lists forks", () => {
  test("each fork is listed beneath Integration with its title, origin and status in words, in the studio's order, linking to its address", async () => {
    open("/integration", {
      forks: [
        seed({ title: "Warmer palette", origin: "a1b2c3d4e5f6", status_words: "Idle, nothing is running" }),
        seed({ fork_id: otherForkId, title: "Cooler palette", origin: "9z8y7x6w5v4u", status_words: "Idle, nothing is running" }),
      ],
    });
    const forks = await forkList();

    const items = await forks.findAllByRole("listitem");
    expect(items.map((item) => within(item).getByRole("link").textContent)).toEqual([
      expect.stringContaining("Warmer palette"),
      expect.stringContaining("Cooler palette"),
    ]);
    const link = forks.getByRole("link", { name: /Warmer palette/ });
    expect(link).toHaveAttribute("href", `/forks/${forkId}`);
    expect(within(link).getByText("From result a1b2c3d4")).toBeVisible();
    expect(within(link).getByText("Idle, nothing is running")).toBeVisible();
    const nav = await sidebar();
    const integration = nav.getByRole("link", { name: "Integration" });
    expect(integration.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  test("the open fork is marked and Integration is not", async () => {
    open(`/forks/${otherForkId}`, { forks: [seed(), seed({ fork_id: otherForkId, title: "Cooler palette" })] });
    const forks = await forkList();

    await waitFor(() => expect(forks.getByRole("link", { name: /Cooler palette/ })).toHaveAttribute("aria-current", "page"));
    expect(forks.getByRole("link", { name: /Warmer palette/ })).not.toHaveAttribute("aria-current");
    expect((await sidebar()).getByRole("link", { name: "Integration" })).not.toHaveAttribute("aria-current");
  });

  test("a project with no forks lists none", async () => {
    open("/integration");
    await (await sidebar()).findByRole("link", { name: "Integration" });
    expect(screen.queryByRole("list", { name: "Forks" })).toBeNull();
  });

  test("a damaged fork is named in the studio's words and is no link, and the other forks stay listed and open", async () => {
    const words = `The fork ${otherForkId} has a damaged record, so it cannot be opened. The other forks are not affected.`;
    open("/integration", { forks: [seed(), seed({ fork_id: otherForkId, damaged: words })] });
    const forks = await forkList();

    expect(await forks.findByText(words)).toBeVisible();
    expect(forks.getAllByRole("link")).toHaveLength(1);
    expect(forks.getByRole("link", { name: /Warmer palette/ })).toHaveAttribute("href", `/forks/${forkId}`);
  });

  test("the status is the studio's words in the sidebar and in the workspace, which hard-code none", async () => {
    open(`/forks/${forkId}`, { forks: [seed({ status_words: "Resting, nothing is running" })] });
    const main = within(await screen.findByRole("main"));

    expect(await main.findByText("Resting, nothing is running")).toBeVisible();
    expect((await forkList()).getByText("Resting, nothing is running")).toBeVisible();
    expect(screen.queryByText("Idle")).toBeNull();
  });
});

describe("the list converges on durable state", () => {
  test("a fork made in another window appears and leaves the reader's selection, address and draft alone", async () => {
    const studio = open("/integration", { forks: [seed()] });
    const user = userEvent.setup();
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });
    await user.type(await within(conversation).findByRole("textbox", { name: "Message" }), "half written");
    const nav = await sidebar();
    const integration = nav.getByRole("link", { name: "Integration" });

    await act(async () => studio.forks.add(seed({ fork_id: otherForkId, title: "Cooler palette" })));

    expect(await nav.findByRole("link", { name: /Cooler palette/ })).toBeVisible();
    expect(nav.getByRole("link", { name: "Integration" })).toBe(integration);
    expect(integration).toHaveAttribute("aria-current", "page");
    expect(window.location.pathname).toBe("/integration");
    expect(within(conversation).getByRole("textbox", { name: "Message" })).toHaveValue("half written");
    expect(studio.viewed.filter((location) => location !== "integration")).toEqual([]);
  });

  test("after the event stream reconnects the list shows the forks made and renamed while it was down", async () => {
    const studio = open("/integration", { forks: [seed()] });
    const forks = await forkList();
    await forks.findByRole("link", { name: /Warmer palette/ });

    studio.events.drop();
    studio.forks.renameElsewhere(forkId, "Warmest palette", { announce: false });
    studio.forks.add(seed({ fork_id: otherForkId, title: "Cooler palette" }));
    expect(forks.queryByRole("link", { name: /Cooler palette/ })).toBeNull();
    await act(async () => studio.events.reconnect(0));

    expect(await forks.findByRole("link", { name: /Cooler palette/ })).toBeVisible();
    expect(forks.getByRole("link", { name: /Warmest palette/ })).toBeVisible();
  });

  test("a fork renamed in another window shows its new title in the sidebar, the header and the conversation", async () => {
    const studio = open(`/forks/${forkId}`, { forks: [seed()] });
    const main = within(await screen.findByRole("main"));
    await main.findByRole("heading", { level: 1, name: "Warmer palette" });

    await act(async () => studio.forks.renameElsewhere(forkId, "Warmest palette"));

    expect(await main.findByRole("heading", { level: 1, name: "Warmest palette" })).toBeVisible();
    expect((await forkList()).getByRole("link", { name: /Warmest palette/ })).toHaveAttribute("href", `/forks/${forkId}`);
    expect(await within(screen.getByRole("complementary", { name: "Conversation" })).findByRole("heading", { name: "Warmest palette" })).toBeVisible();
  });
});

describe("renaming", () => {
  async function openRename() {
    const studio = open(`/forks/${forkId}`, { forks: [seed()] });
    const main = within(await screen.findByRole("main"));
    const user = userEvent.setup();
    await user.click(await main.findByRole("button", { name: "Rename fork" }));
    const title = main.getByRole("textbox", { name: "Fork title" });
    return { studio, main, user, title };
  }

  test("the operator renames the fork in its header, and the sidebar, header and conversation show the new title at the same address", async () => {
    const { studio, main, user, title } = await openRename();
    expect(title).toHaveValue("Warmer palette");

    await user.clear(title);
    await user.type(title, "Cooler palette");
    await user.click(main.getByRole("button", { name: "Save title" }));

    expect(await main.findByRole("heading", { level: 1, name: "Cooler palette" })).toBeVisible();
    expect(main.queryByRole("textbox", { name: "Fork title" })).toBeNull();
    expect((await forkList()).getByRole("link", { name: /Cooler palette/ })).toHaveAttribute("href", `/forks/${forkId}`);
    expect(within(screen.getByRole("complementary", { name: "Conversation" })).getByRole("heading", { name: "Cooler palette" })).toBeVisible();
    expect(window.location.pathname).toBe(`/forks/${forkId}`);
    expect(studio.forks.renameCount(forkId)).toBe(1);
  });

  test("a refused title shows the studio's words, keeps the old title and the typed text, and can be corrected", async () => {
    const { main, user, title } = await openRename();

    await user.clear(title);
    await user.type(title, "   ");
    await user.click(main.getByRole("button", { name: "Save title" }));

    expect(await main.findByText("A fork needs a title with at least one character.")).toBeVisible();
    expect(main.getByRole("heading", { level: 1, name: "Warmer palette" })).toBeVisible();
    expect(main.getByRole("textbox", { name: "Fork title" })).toHaveValue("   ");
    await user.clear(main.getByRole("textbox", { name: "Fork title" }));
    await user.type(main.getByRole("textbox", { name: "Fork title" }), "Cooler palette{Enter}");
    expect(await main.findByRole("heading", { level: 1, name: "Cooler palette" })).toBeVisible();
    expect(main.queryByText("A fork needs a title with at least one character.")).toBeNull();
  });

  test("Cancel and Escape leave the title as it was and send nothing", async () => {
    const { studio, main, user, title } = await openRename();

    await user.type(title, " edited");
    await user.click(main.getByRole("button", { name: "Cancel" }));

    expect(main.queryByRole("textbox", { name: "Fork title" })).toBeNull();
    expect(main.getByRole("heading", { level: 1, name: "Warmer palette" })).toBeVisible();
    await user.click(main.getByRole("button", { name: "Rename fork" }));
    expect(main.getByRole("textbox", { name: "Fork title" })).toHaveValue("Warmer palette");
    await user.keyboard("{Escape}");
    expect(main.queryByRole("textbox", { name: "Fork title" })).toBeNull();
    expect(studio.forks.renameCount(forkId)).toBe(0);
  });
});

describe("reopening", () => {
  test("after a rename and a restart the root address returns to the fork with its new title, one origin link and the sidebar entry marked", async () => {
    open("/", { forks: [seed({ title: "Cooler palette" })], location: `forks/${forkId}` });
    const main = within(await screen.findByRole("main"));

    expect(await main.findByRole("heading", { level: 1, name: "Cooler palette" })).toBeVisible();
    await waitFor(() => expect(window.location.pathname).toBe(`/forks/${forkId}`));
    expect(main.getAllByRole("link", { name: /Forked from/ })).toHaveLength(1);
    expect(main.getByRole("link", { name: /Forked from/ })).toHaveAttribute("href", "/results/a1");
    expect((await forkList()).getByRole("link", { name: /Cooler palette/ })).toHaveAttribute("aria-current", "page");
  });
});

describe("the fork workspace while it loads and as events arrive", () => {
  test("no inherited version shows while the fork's version list loads, and the newest shows once it has", async () => {
    const studio = fakeStudio({
      project: lighthouse,
      forks: [seed({ laterVersions: [{}] })],
    });
    const release = studio.forks.holdVersionList(forkId);
    window.history.replaceState(null, "", `/forks/${forkId}`);
    render(<App api={studio.api} events={studio.events.open} />);
    const main = within(await screen.findByRole("main"));
    await main.findByRole("heading", { level: 1, name: "Warmer palette" });

    await waitFor(() => expect(studio.requests).toContain(`GET /api/project/forks/${forkId}/proposal/versions`));
    expect(main.queryByText(/^Version /)).toBeNull();

    await act(async () => release());

    expect(await main.findByText("Version 2222222")).toBeVisible();
    expect(main.queryByText("Version 1111111")).toBeNull();
  });

  test("a thread event for another fork refetches nothing of the open fork or of Integration, and one for the open fork refetches only its own conversation and versions", async () => {
    const studio = open(`/forks/${forkId}`, { forks: [seed(), seed({ fork_id: otherForkId, title: "Cooler palette" })] });
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });
    await within(conversation).findByRole("group", { name: "Fork divider" });
    await screen.findByText("Version 1111111");
    const mark = studio.requests.length;

    await act(async () => studio.events.emit("thread", { thread: otherForkId, revision: 1 }));
    await act(async () => undefined);
    expect(studio.requests.slice(mark).filter((line) => line.startsWith("GET "))).toEqual([]);

    await act(async () => studio.events.emit("thread", { thread: forkId, revision: 2 }));
    await waitFor(() => expect(studio.requests.slice(mark)).toContain(`GET /api/project/forks/${forkId}/conversation`));
    const fetched = studio.requests.slice(mark).filter((line) => line.startsWith("GET "));
    expect([...new Set(fetched)].sort()).toEqual(
      [`GET /api/project/forks/${forkId}/conversation`, `GET /api/project/forks/${forkId}/proposal/versions`].sort(),
    );
    expect(fetched.filter((line) => line.includes(otherForkId))).toEqual([]);
  });

  test("while Integration is open a fork's thread event refetches neither Integration's conversation nor its versions", async () => {
    const studio = open("/integration", { forks: [seed()] });
    const conversation = await screen.findByRole("complementary", { name: "Conversation" });
    await within(conversation).findByRole("textbox", { name: "Message" });
    await waitFor(() => expect(studio.requests).toContain("GET /api/project/proposal/versions"));
    const mark = studio.requests.length;

    await act(async () => studio.events.emit("thread", { thread: forkId, revision: 2 }));
    await act(async () => undefined);
    expect(studio.requests.slice(mark).filter((line) => line.startsWith("GET "))).toEqual([]);
    await act(async () => studio.events.emit("thread", { thread: "integration", revision: 1 }));
    await waitFor(() => expect(studio.requests.slice(mark)).toContain("GET /api/project/conversations/integration"));

    const fetched = studio.requests.slice(mark).filter((line) => line.startsWith("GET "));
    expect(fetched.filter((line) => line.includes("/proposal/versions"))).toEqual([]);
    expect(fetched.filter((line) => line === "GET /api/project/conversations/integration")).toHaveLength(1);
  });
});
