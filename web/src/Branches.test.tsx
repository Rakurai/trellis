import { screen, waitFor, within } from "@testing-library/react";
import { branchTree, renderStudio, treeBranch, workspaceRoutes } from "./testSupport";

const tree = () =>
  branchTree(
    [
      treeBranch("trunk", { default: true, current: "i7" }),
      treeBranch("warmer", { origin: { branch: "trunk", iteration: "i2" }, current: "i3" }),
      treeBranch("sketch", { origin: { branch: "warmer", iteration: "i3" }, current: null }),
    ],
    "trunk",
  );

const routes = () =>
  workspaceRoutes({
    "GET /api/project/branches": tree,
    "GET /api/project/branches/trunk/card": () => ({ open: null }),
    "GET /api/project/branches/trunk/history": () => ({ branch: "trunk", page: 1, next_page: null, items: [] }),
    "GET /api/project/branches/trunk/thread": () => ({ id: "t1", branch: "trunk", parent: null, shared: 0, revision: 0, entries: [] }),
  });

const itemOf = (name: string) => screen.getByRole("link", { name: new RegExp(`^${name}`) }).closest("li") as HTMLElement;
// A branch's own row: its `li` without the nested list of the branches made from it, which sit inside that `li`.
const ownRowOf = (name: string) => {
  const row = itemOf(name).cloneNode(true) as HTMLElement;
  row.querySelectorAll("ul, ol").forEach((nested) => nested.remove());
  return row;
};
const parentOf = (name: string) => itemOf(name).parentElement?.closest("li")?.querySelector("a")?.textContent ?? null;

test("the sidebar shows the branches as a tree by origin, the default branch in words, and each current workflow or its absence", async () => {
  renderStudio(routes(), { path: "/branch/trunk" });
  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  await within(sidebar).findByRole("link", { name: /^sketch/ });

  expect(parentOf("trunk")).toBeNull();
  expect(parentOf("warmer")).toMatch(/^trunk/);
  expect(parentOf("sketch")).toMatch(/^warmer/);
  expect(within(itemOf("warmer")).getByText("From trunk at i2")).toBeVisible();
  expect(within(itemOf("sketch")).getByText("From warmer at i3")).toBeVisible();
  expect(within(itemOf("trunk")).getByText("Current workflow: i7")).toBeVisible();
  expect(within(itemOf("warmer")).getByText("Current workflow: i3")).toBeVisible();
  expect(within(itemOf("sketch")).getByText("No workflow yet")).toBeVisible();
  expect(within(sidebar).getAllByText("Default")).toHaveLength(1);
  expect(within(itemOf("trunk")).getByText("Default")).toBeVisible();
  expect(ownRowOf("trunk").textContent).not.toMatch(/From /);
  expect(ownRowOf("warmer").textContent).toMatch(/From trunk at i2/);
  expect(screen.getByRole("link", { name: /^trunk/ })).toHaveAttribute("aria-current", "page");
  expect(screen.queryByRole("button", { name: /Delete branch/ })).toBeNull();
});

test("the workspace opens the default branch Optimus names, and a branch the tree no longer lists gives way to it", async () => {
  renderStudio(routes(), { path: "/" });
  await waitFor(() => expect(window.location.pathname).toBe("/branch/trunk"));
  expect(await screen.findByRole("heading", { name: "trunk" })).toBeVisible();
});

test("a branch address that is not in the tree goes to the default branch", async () => {
  renderStudio(routes(), { path: "/branch/gone" });
  await waitFor(() => expect(window.location.pathname).toBe("/branch/trunk"));
});

test("the sidebar shows the starting workflow and an operation Optimus reports on open", async () => {
  renderStudio({
    ...routes(),
    "GET /api/project/branches": () => ({
      ...branchTree([treeBranch("trunk", { default: true, current: null, has_initial_artifact: true, running: true })], "trunk"),
      activity: { operation: "change", on: "i1", branch: "trunk" },
    }),
  }, { path: "/branch/trunk" });

  expect(await screen.findByText("Current workflow: starting artifact")).toBeVisible();
  expect(screen.getByText("Running change on i1 (trunk)")).toBeVisible();
  expect(screen.queryByText("No workflow yet")).toBeNull();
});
