import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";
import { missedPolish, passed, revision, scoredSlot } from "./mainFixtures";

/*
 * Slice #169, R8 and R9: a Main revision opens at /main/revisions/:number in the workspace region of the sidebar,
 * workspace and conversation layout, Main appears in the sidebar and header with its revision, and a Main change
 * reaches an open client. The wire contract these tests fake is in tests/main_support.py.
 *
 * Copy fixed here. The revision view is a region named "Main revision <n>" with a heading of the same words, "Evaluation
 * version <v>", a "Workflow" heading listing node types, each check as "<label>, <kind>, <Output n | All outputs>:
 * <Passed | Failed | Unverified>", each missed optional target as "Missed optional target: <label>, <Output n | All
 * outputs>: <failed | missing evidence>", the conversation position as the result view words it, each output as an image
 * named "Output <n>" or the text "Image unavailable", and a link named "Open the source result" to the result's link.
 * The sidebar lists Main as a link named "Main · revision <n>" to /main/revisions/<n>, or the text "Main · empty" when
 * there is none, and the header chip reads the same.
 */

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

function openRevision(path = "/main/revisions/1", options: Parameters<typeof fakeStudio>[0] = {}) {
  visit(path);
  const studio = fakeStudio({ project: lighthouse, main: { revisions: { 1: revision(1, "a1") } }, ...options });
  render(<App api={studio.api} events={studio.events.open} />);
  return studio;
}

test("the revision opens in the workspace region between the sidebar and the conversation with everything the story names", async () => {
  openRevision();

  const view = await screen.findByRole("region", { name: "Main revision 1" });
  const workspace = screen.getByRole("main");
  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });
  const conversation = screen.getByRole("complementary", { name: "Conversation" });
  expect(screen.getAllByRole("main")).toHaveLength(1);
  expect(workspace).toContainElement(view);
  expect(workspace).not.toContainElement(sidebar);
  expect(sidebar.compareDocumentPosition(workspace) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(workspace.compareDocumentPosition(conversation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(conversation).getByRole("heading", { name: "Integration" })).toBeVisible();
  expect(within(view).getByRole("heading", { name: "Main revision 1" })).toBeVisible();
  expect(within(view).getByRole("heading", { name: "Workflow" })).toBeVisible();
  expect(within(view).getByText(/LoadImage/)).toBeVisible();
  expect(within(view).getByText("Evaluation version ev-1")).toBeVisible();
  expect(within(view).getByText("Aesthetic floor, required, Output 1: Passed")).toBeVisible();
  expect(within(view).getByText("Conversation position: after 4 records of the Integration conversation")).toBeVisible();
  expect(within(view).getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(within(view).getByRole("link", { name: "Open the source result" })).toHaveAttribute("href", "/results/a1");
});

test("a missed optional target and an output whose image is gone are shown in words", async () => {
  openRevision("/main/revisions/1", {
    main: {
      revisions: {
        1: revision(1, "a1", {
          verdicts: [passed],
          missed_optional_targets: [missedPolish],
          outputs: [{ ...scoredSlot("a1"), image: { kind: "unavailable" } }],
        }),
      },
    },
  });

  const view = within(await screen.findByRole("region", { name: "Main revision 1" }));

  expect(view.getByText("Missed optional target: Polish, Output 1: failed")).toBeVisible();
  expect(view.getByText("Image unavailable")).toBeVisible();
  expect(view.queryByRole("img", { name: "Output 1" })).not.toBeInTheDocument();
});

test("viewing a revision records its location, and the root address returns to it", async () => {
  const studio = openRevision();
  await screen.findByRole("region", { name: "Main revision 1" });
  await waitFor(() => expect(studio.viewed).toEqual(["main/revisions/1"]));

  visit("/");
  const returned = fakeStudio({ project: lighthouse, main: { revisions: { 1: revision(1, "a1") } }, location: "main/revisions/1" });
  render(<App api={returned.api} />);

  await waitFor(() => expect(window.location.pathname).toBe("/main/revisions/1"));
  expect((await screen.findAllByRole("region", { name: "Main revision 1" })).length).toBeGreaterThan(0);
});

test("an address naming no revision is explained in the studio's words inside the layout, and is not recorded", async () => {
  const studio = openRevision("/main/revisions/7");

  const workspace = await screen.findByRole("main");

  expect(await within(workspace).findByText("Main has no revision 7.")).toBeVisible();
  expect(within(workspace).queryByRole("region", { name: /Main revision/ })).not.toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
  expect(screen.getByRole("complementary", { name: "Conversation" })).toBeVisible();
  expect(studio.viewed).toEqual([]);
});

test("a revision that cannot be read is a visible failure and Main is not shown as empty", async () => {
  const message = "Main's revision records cannot be read. Restore them from the project's history.";
  openRevision("/main/revisions/1", { main: { revisions: {}, unreadable: message } });

  const workspace = await screen.findByRole("main");
  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });

  expect(await within(workspace).findByText(message)).toBeVisible();
  expect(await within(sidebar).findByText(message)).toBeVisible();
  expect(screen.queryByText("Main · empty")).not.toBeInTheDocument();
});

test("the sidebar lists Main with its revision as a link and the header chip reads the same", async () => {
  visit("/integration");
  const studio = fakeStudio({ project: lighthouse, main: { revisions: { 1: revision(1, "a1") } } });
  render(<App api={studio.api} />);

  const workspace = await screen.findByRole("main");
  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });

  expect(await within(sidebar).findByRole("link", { name: "Main · revision 1" })).toHaveAttribute("href", "/main/revisions/1");
  expect(within(workspace).getByText("Main · revision 1")).toBeVisible();
  expect(screen.queryByText("Main · empty")).not.toBeInTheDocument();
});

test("with no revision Main reads as empty in the sidebar, which has nothing to open, and in the header", async () => {
  visit("/integration");
  const studio = fakeStudio({ project: lighthouse });
  render(<App api={studio.api} />);

  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });

  expect(within(sidebar).getByText("Main · empty")).toBeVisible();
  expect(within(sidebar).queryByRole("link", { name: /Main/ })).not.toBeInTheDocument();
  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();
});

test("the revision's sidebar entry is marked as current and the way back to Integration works", async () => {
  openRevision();
  const user = userEvent.setup();
  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });

  expect(await within(sidebar).findByRole("link", { name: "Main · revision 1" })).toHaveAttribute("aria-current", "page");
  await user.click(within(sidebar).getByRole("link", { name: "Integration" }));

  await waitFor(() => expect(window.location.pathname).toBe("/integration"));
  expect(screen.queryByRole("region", { name: "Main revision 1" })).not.toBeInTheDocument();
});

test("a Main change announced on the event stream reaches an open client, and a reconnect converges one that missed it", async () => {
  visit("/integration");
  const studio = fakeStudio({ project: lighthouse });
  render(<App api={studio.api} events={studio.events.open} />);
  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  expect(await within(sidebar).findByText("Main · empty")).toBeVisible();

  studio.main.addRevisionQuietly(1, revision(1, "a1"));
  await act(async () => studio.events.emit("main", { revision_count: 1, latest_revision: 1 }));

  expect(await within(sidebar).findByRole("link", { name: "Main · revision 1" })).toBeVisible();
  expect(within(screen.getByRole("main")).getByText("Main · revision 1")).toBeVisible();

  studio.events.drop();
  studio.main.addRevisionQuietly(2, revision(2, "a2"));
  await act(async () => studio.events.reconnect(0));

  expect(await within(sidebar).findByRole("link", { name: "Main · revision 2" })).toHaveAttribute("href", "/main/revisions/2");
});
