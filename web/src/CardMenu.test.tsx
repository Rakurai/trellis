import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { branchList, branchView, openCardView, recordCard, recordsPage, refusal, renderStudio, workspaceRoutes } from "./testSupport";

const first = recordCard({ commit: "1".repeat(40), request: "Start from the lighthouse" });

test("Branch from here proposes a name the operator edits, shows the studio's refusal, then opens the new branch with a slash in its name", async () => {
  const made: unknown[] = [];
  const studio = renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([first]),
      "GET /api/project/branches": () => branchList({ branches: [branchView("main"), ...(made.length > 1 ? [branchView("try/grain")] : [])] }),
      "POST /api/project/branches": async (request) => {
        made.push(await request.json());
        return made.length === 1 ? refusal(409, "branch_exists", "A branch named branch-1111111 already exists.") : branchView("try/grain");
      },
      "GET /api/project/branches/try%2Fgrain/card": () => openCardView(),
      "GET /api/project/branches/try%2Fgrain/records": () => recordsPage(),
      "GET /api/project/branches/try%2Fgrain/thread": () => ({ id: "t2", branch: "try/grain", parent: "main", shared: 0, revision: 0, entries: [] }),
    }),
  );
  await userEvent.click(await screen.findByRole("button", { name: "Actions for Start from the lighthouse" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Branch from here" }));

  const dialog = await screen.findByRole("dialog", { name: "Branch from here" });
  const name = within(dialog).getByRole("textbox", { name: "Branch name" });
  expect(name).toHaveValue("branch-1111111");
  await userEvent.click(within(dialog).getByRole("button", { name: "Make branch" }));
  expect(await within(dialog).findByText("A branch named branch-1111111 already exists.")).toBeVisible();

  await userEvent.clear(name);
  await userEvent.type(name, "try/grain");
  await userEvent.click(within(dialog).getByRole("button", { name: "Make branch" }));

  expect(await screen.findByRole("heading", { name: "try/grain" })).toBeVisible();
  expect(made).toEqual([
    { name: "branch-1111111", from: first.commit, parent: "main" },
    { name: "try/grain", from: first.commit, parent: "main" },
  ]);
  expect(window.location.pathname).toBe("/branch/try/grain");
  expect(studio.calls).toContain("GET /api/project/branches/try%2Fgrain/thread");
});
