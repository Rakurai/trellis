import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { fakeStudio } from "../fakeStudio";
import { DemoApp } from "./DemoApp";

/*
 * The demo session at the browser's boundary: `DemoApp` renders the real `App` with in-memory dependencies and keeps its
 * state in the storage it is given, as the explicit demo entry gives it the tab's `sessionStorage`. A page refresh is a
 * second render over the same storage. There is no server, so the global `fetch` is replaced by one that fails the test if
 * anything reaches it.
 *
 * Copy fixed here: a region "Demo session" holding a button "Reset demo", on the project chooser and in the workspace; a
 * chooser list "Projects" of buttons named by project; a textbox "Project title" and a button "Start project" to begin a
 * named project; and a button "All projects" in the project sidebar that returns to the chooser. The populated example is
 * "Rain study". Reset closes the open project and returns to the chooser. The remaining names are the real app's own.
 */

const EXAMPLE = "Rain study";

let network: ReturnType<typeof vi.fn>;

beforeEach(() => {
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  network = vi.fn(() => Promise.reject(new Error("The demo reached the network.")));
  vi.stubGlobal("fetch", network);
});

afterEach(() => {
  expect(network).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});

/** A page load over the tab's storage; unmounting and launching again is a refresh. */
function launch() {
  return render(<DemoApp storage={window.sessionStorage} />);
}

async function chooser() {
  return within(await screen.findByRole("list", { name: "Projects" }));
}

const sidebar = async () => within(await screen.findByRole("navigation", { name: "Project sidebar" }));

async function openExample(user: ReturnType<typeof userEvent.setup>) {
  await user.click((await chooser()).getByRole("button", { name: EXAMPLE }));
}

async function startProject(user: ReturnType<typeof userEvent.setup>, title: string) {
  const field = await screen.findByRole("textbox", { name: "Project title" });
  await user.clear(field);
  await user.type(field, title);
  await user.click(screen.getByRole("button", { name: "Start project" }));
}

async function send(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(await screen.findByRole("textbox", { name: "Message" }), text);
  await user.click(screen.getByRole("button", { name: "Send" }));
}

async function openSourceResult(user: ReturnType<typeof userEvent.setup>) {
  await user.click((await sidebar()).getByRole("link", { name: /^Main/ }));
  await user.click(await screen.findByRole("link", { name: "Open the source result" }));
  return within(await screen.findByRole("region", { name: "Result" }));
}

test("the demo names itself, offers projects by name and never asks for a filesystem path", async () => {
  launch();

  const demo = within(await screen.findByRole("region", { name: "Demo session" }));
  expect(demo.getByRole("button", { name: "Reset demo" })).toBeEnabled();
  expect((await chooser()).getByRole("button", { name: EXAMPLE })).toBeVisible();
  expect(screen.queryByRole("textbox", { name: "Project directory" })).toBeNull();

  await openExample(userEvent.setup());
  const inside = within(await screen.findByRole("region", { name: "Demo session" }));
  expect(inside.getByRole("button", { name: "Reset demo" })).toBeEnabled();
});

test("the populated example opens to a synthetic image with the shared iteration card, and a refresh recovers the selected result", async () => {
  const user = userEvent.setup();
  const view = launch();
  await openExample(user);

  const result = await openSourceResult(user);
  const card = within(await result.findByRole("region", { name: "Iteration" }));
  const identity = card.getByLabelText("Identity").textContent;
  expect(identity).toBeTruthy();
  // The picture and the card's output are local: a path to the origin would be a request to a server the demo does not have.
  for (const picture of [...result.getAllByRole("img")]) expect(picture.getAttribute("src")).toMatch(/^(data|blob):/);
  expect(result.getByRole("img", { name: "Output 1" })).toBeVisible();

  view.unmount();
  window.history.replaceState(null, "", "/");
  launch();

  const recovered = within(await screen.findByRole("region", { name: "Result" }));
  expect(within(await recovered.findByRole("region", { name: "Iteration" })).getByLabelText("Identity")).toHaveTextContent(identity ?? "");
});

test("a new project opens on empty Main under an editable unique title and is found again by name", async () => {
  const user = userEvent.setup();
  launch();

  const offered = (await screen.findByRole("textbox", { name: "Project title" })) as HTMLInputElement;
  expect(offered.value.trim()).not.toBe("");
  expect(offered.value).not.toBe(EXAMPLE);

  await startProject(user, "Harbor lights");
  const side = await sidebar();
  expect(side.getByText("Harbor lights")).toBeVisible();
  expect(side.getByText("Main · empty")).toBeVisible();

  await user.click(side.getByRole("button", { name: "All projects" }));
  const projects = await chooser();
  expect(projects.getByRole("button", { name: "Harbor lights" })).toBeVisible();
  expect(projects.getByRole("button", { name: EXAMPLE })).toBeVisible();
  const next = screen.getByRole("textbox", { name: "Project title" }) as HTMLInputElement;
  expect(next.value).not.toBe("Harbor lights");

  await startProject(user, EXAMPLE);
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Project sidebar" })).toBeNull();
  expect((await chooser()).getAllByRole("button", { name: EXAMPLE })).toHaveLength(1);
});

test("a conversation gets its scripted reply and, with the open project, survives returning by name and a refresh", async () => {
  const user = userEvent.setup();
  const view = launch();
  await startProject(user, "Harbor lights");

  await send(user, "a quiet harbor at night");
  const thread = within(await screen.findByRole("complementary", { name: "Conversation" }));
  expect(await thread.findByText("a quiet harbor at night")).toBeVisible();
  // The operator's message and the scripted reply are the thread's two paragraphs; the reply has finished, so nothing is left to stop.
  await waitFor(() => expect(thread.getAllByRole("paragraph")).toHaveLength(2));
  expect(screen.queryByRole("button", { name: "Stop reply" })).toBeNull();

  await user.click((await sidebar()).getByRole("button", { name: "All projects" }));
  await user.click((await chooser()).getByRole("button", { name: EXAMPLE }));
  await user.click((await sidebar()).getByRole("button", { name: "All projects" }));
  await user.click((await chooser()).getByRole("button", { name: "Harbor lights" }));
  expect(await within(await screen.findByRole("complementary", { name: "Conversation" })).findByText("a quiet harbor at night")).toBeVisible();

  view.unmount();
  window.history.replaceState(null, "", "/");
  launch();
  expect(await within(await screen.findByRole("complementary", { name: "Conversation" })).findByText("a quiet harbor at night")).toBeVisible();
  expect((await sidebar()).getByText("Harbor lights")).toBeVisible();
});

test("Reset demo restores only the starting examples and their starting conversations", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");
  await user.click((await sidebar()).getByRole("button", { name: "All projects" }));
  await openExample(user);
  await send(user, "scratch note");
  expect(await within(await screen.findByRole("complementary", { name: "Conversation" })).findByText("scratch note")).toBeVisible();
  await openSourceResult(user);

  await user.click(within(screen.getByRole("region", { name: "Demo session" })).getByRole("button", { name: "Reset demo" }));

  const projects = await chooser();
  expect(projects.getByRole("button", { name: EXAMPLE })).toBeVisible();
  expect(projects.queryByRole("button", { name: "Harbor lights" })).toBeNull();
  await openExample(user);
  expect(await within(await screen.findByRole("complementary", { name: "Conversation" })).findByRole("heading", { name: "Integration" })).toBeVisible();
  expect(screen.queryByText("scratch note")).toBeNull();
  expect((await sidebar()).getByRole("link", { name: /^Main/ })).toBeVisible();
});

test("the regular app never falls back to demo data", async () => {
  const studio = fakeStudio();
  render(<App api={studio.api} />);

  expect(await screen.findByRole("textbox", { name: "Project directory" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Demo session" })).toBeNull();
  expect(screen.queryByRole("list", { name: "Projects" })).toBeNull();
  expect(screen.queryByText(EXAMPLE)).toBeNull();
});
