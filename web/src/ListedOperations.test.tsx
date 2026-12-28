import { screen, within } from "@testing-library/react";
import { branchList, branchView, historyPage, openCard, openCardView, refusal, renderStudio, workspaceRoutes } from "./testSupport";
import type { BranchView } from "./queries";

/** A branch with the actions Optimus's `status` lists for it. */
const listing = (name: string, actions: string[]) => ({ ...branchView(name), actions }) as BranchView;

const thread = (branch: string) => ({ id: `t-${branch}`, branch, parent: null, shared: 0, revision: 0, entries: [] });

/** The routes of a branch that has a change draft open. */
const withDraft = (branch: string) => ({
  [`GET /api/project/branches/${branch}/card`]: () => openCardView({ open: openCard({ change: "Make the sky red" }) }),
  [`GET /api/project/branches/${branch}/history`]: () => historyPage([], null, branch),
  [`GET /api/project/branches/${branch}/thread`]: () => thread(branch),
  "GET /api/project/row-kinds": () => ({ measurements: [], row_kinds: [] }),
  "GET /api/project/plugin-inputs": () => ({ inputs: [] }),
  [`POST /api/project/branches/${branch}/card/validate`]: () => ({ valid: true, errors: [], sample_count: 1, removed: [], every_image_removed: [] }),
});

const tree = [listing("main", ["change", "integrate"]), listing("locked", ["explore", "discard"])];

test.each(["locked", "main"])("the draft stays editable and approval follows the actions on %s", async (branch) => {
  renderStudio(workspaceRoutes({ "GET /api/project/branches": () => branchList({ branches: tree }), ...withDraft(branch) }), { path: `/branch/${branch}` });

  const change = await screen.findByRole("textbox", { name: "What to change" });
  expect(change).toBeEnabled();
  expect(change).toHaveValue("Make the sky red");
  expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled();
  const approve = screen.queryByRole("button", { name: "Approve & Go" });
  if (branch === "locked") expect(approve).toBeNull();
  else expect(approve).toBeVisible();
});

test("a draft without a readable list of actions offers no Approve & Go", async () => {
  renderStudio(workspaceRoutes({
    "GET /api/project/branches": () => refusal(422, "record_refused", "Status unavailable"),
    ...withDraft("main"),
  }), { path: "/branch/main" });

  expect(await within(await screen.findByRole("navigation", { name: "Project sidebar" })).findByText("Status unavailable")).toBeVisible();
  expect(await screen.findByRole("textbox", { name: "What to change" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Approve & Go" })).toBeNull();
});
