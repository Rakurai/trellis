import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { branchList, branchView, cardsView, refusal, renderStudio, workspaceRoutes } from "./testSupport";

const source = { sha: "3".repeat(40), title: "Add film grain" };
const integration = (approvable: boolean) => branchView("integrate-3333333", { integrates: source, approvable });
const branchRoutes = (approvable: boolean) => ({
  "GET /api/project/branches": () => branchList({ branches: [branchView("main"), integration(approvable)] }),
  "GET /api/project/branches/integrate-3333333/cards": () => cardsView(),
  "GET /api/project/branches/integrate-3333333/thread": () => ({ id: "t2", branch: "integrate-3333333", parent: "main", shared: 0, revision: 0, entries: [] }),
});

test("an integration branch names its card and Main, and offers Approve only when the studio does", async () => {
  renderStudio(workspaceRoutes(branchRoutes(false)), { path: "/branch/integrate-3333333" });
  expect(await screen.findByText(/brings card 3333333, “Add film grain”, into Main/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("Approve says what it does, adds the result to Main and opens Main", async () => {
  let approved = false;
  const studio = renderStudio(
    workspaceRoutes({
      ...branchRoutes(true),
      "GET /api/project/branches": () => branchList({ branches: approved ? [branchView("main")] : [branchView("main"), integration(true)] }),
      "POST /api/project/branches/integrate-3333333/approve": () => ((approved = true), { commit: "4".repeat(40) }),
    }),
    { path: "/branch/integrate-3333333" },
  );
  expect(await screen.findByText("Adds this branch's result to Main as one card and removes the branch.")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Approve" }));

  expect(await screen.findByRole("heading", { name: "Main", level: 2 })).toBeVisible();
  expect(window.location.pathname).toBe("/branch/main");
  expect(studio.calls).toContain("POST /api/project/branches/integrate-3333333/approve");
});

test("when Main moved, the studio's message comes with Start again, which deletes the branch and integrates the same card again", async () => {
  const calls: unknown[] = [];
  let restarted = false;
  renderStudio(
    workspaceRoutes({
      ...branchRoutes(true),
      "POST /api/project/branches/integrate-3333333/approve": () => refusal(409, "target_moved", "Main moved since this branch was made."),
      "DELETE /api/project/branches/integrate-3333333": () => (calls.push("delete"), new Response(null, { status: 204 })),
      "POST /api/project/branches": async (request) => (calls.push(await request.json()), (restarted = true), integration(false)),
      "POST /api/project/branches/integrate-3333333/thread/messages": async (request) => (calls.push(await request.json()), { message_id: "m1", reply_id: "r1" }),
    }),
    { path: "/branch/integrate-3333333" },
  );
  await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
  expect(await screen.findByText("Main moved since this branch was made.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Start again" }));
  await screen.findByText(/brings card 3333333/);
  expect(restarted).toBe(true);
  expect(calls).toEqual([
    "delete",
    { name: "integrate-3333333", from: source.sha, integrates: source.sha },
    { text: "Integrate card 3333333 into Main", attachments: [] },
  ]);
  expect(screen.queryByText("Main moved since this branch was made.")).toBeNull();
});
