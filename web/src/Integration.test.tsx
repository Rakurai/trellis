import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { branchList, branchView, openCardView, refusal, renderStudio, workspaceRoutes } from "./testSupport";

const source = { sha: "3".repeat(40), title: "Add film grain" };
const integration = (approvable: boolean) => branchView("integrate-3333333", { integrates: source, approvable });
const branchRoutes = (approvable: boolean) => ({
  "GET /api/project/branches": () => branchList({ branches: [branchView("main"), integration(approvable)] }),
  "GET /api/project/branches/integrate-3333333/card": () => openCardView(),
  "GET /api/project/branches/integrate-3333333/thread": () => ({ id: "t2", branch: "integrate-3333333", parent: "main", shared: 0, revision: 0, entries: [] }),
});

test("when Main moved, the studio's message is shown and nothing offers to delete the branch and make it again", async () => {
  const calls: unknown[] = [];
  renderStudio(
    workspaceRoutes({
      ...branchRoutes(true),
      "POST /api/project/branches/integrate-3333333/approve": () => refusal(409, "target_moved", "Main moved since this branch was made."),
      "DELETE /api/project/branches/integrate-3333333": () => (calls.push("delete"), new Response(null, { status: 204 })),
      "POST /api/project/branches": async (request) => (calls.push(await request.json()), integration(false)),
    }),
    { path: "/branch/integrate-3333333" },
  );
  await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
  expect(await screen.findByText("Main moved since this branch was made.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Start again" })).toBeNull();
  expect(calls).toEqual([]);
});

test("when Optimus could not give the branch's history, the bar shows its cause, offers no Approve and never behaves as though history were empty", async () => {
  const failed = { ...integration(false), approve_failure: { kind: "record_refused", message: "No such branch.", optimus: { code: "NOT_FOUND", category: "", stage: "", guidance: "", iteration: null, exploration: null, run: null } } } as ReturnType<typeof integration>;
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => branchList({ branches: [branchView("main"), failed] }),
      "GET /api/project/branches/integrate-3333333/card": () => openCardView(),
      "GET /api/project/branches/integrate-3333333/thread": () => ({ id: "t2", branch: "integrate-3333333", parent: "main", shared: 0, revision: 0, entries: [] }),
    }),
    { path: "/branch/integrate-3333333" },
  );

  expect(await screen.findByText(/No such branch\./)).toBeVisible();
  expect(screen.getByText(/NOT_FOUND/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});
