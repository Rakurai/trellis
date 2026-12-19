import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { branchList, branchView, cardsView, refusal, renderStudio, workspaceRoutes } from "./testSupport";

const listing = (...names: string[]) => branchList({ branches: [branchView("main"), ...names.map((name) => branchView(name, name === "busy" ? { running: true } : {}))] });

test("Main and the running branch have no delete, and an integration branch is marked in words", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () =>
        branchList({
          branches: [branchView("main"), branchView("busy", { running: true }), branchView("integrate-1111111", { integrates: { sha: "1".repeat(40), title: "Add film grain" } }), branchView("grain")],
        }),
    }),
  );
  const list = await screen.findByRole("list", { name: "Branches" });
  await within(list).findByText("Integration");
  expect(within(list).getAllByRole("button").map((button) => button.getAttribute("aria-label"))).toEqual(["Delete branch integrate-1111111", "Delete branch grain"]);
  expect(within(list.children[2] as HTMLElement).getByText("Integration")).toBeVisible();
});

test("a delete asks first, naming the branch, and the open branch going away opens Main", async () => {
  let gone = false;
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => (gone ? listing() : listing("grain")),
      "GET /api/project/branches/grain/cards": () => cardsView(),
      "GET /api/project/branches/grain/thread": () => ({ id: "t2", branch: "grain", parent: "main", shared: 0, revision: 0, entries: [] }),
      "DELETE /api/project/branches/grain": () => ((gone = true), new Response(null, { status: 204 })),
    }),
    { path: "/branch/grain" },
  );
  await userEvent.click(await screen.findByRole("button", { name: "Delete branch grain" }));
  const dialog = screen.getByRole("dialog", { name: "Delete branch grain?" });
  expect(gone).toBe(false);

  await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
  expect(await screen.findByRole("heading", { name: "Main", level: 2 })).toBeVisible();
  expect(window.location.pathname).toBe("/branch/main");
  expect(screen.queryByRole("button", { name: "Delete branch grain" })).toBeNull();
});

test("the studio's refusal to delete is shown and the branch stays", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => listing("grain"),
      "DELETE /api/project/branches/grain": () => refusal(409, "branch_protected", "grain cannot be deleted: it is Main or it is running."),
    }),
  );
  await userEvent.click(await screen.findByRole("button", { name: "Delete branch grain" }));
  await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("grain cannot be deleted: it is Main or it is running.")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("link", { name: "grain" })).toBeVisible();
});
