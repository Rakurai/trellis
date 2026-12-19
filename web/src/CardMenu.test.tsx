import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { branchList, branchView, card, cardsView, refusal, renderStudio, workspaceRoutes } from "./testSupport";

const first = card({ sha: "1".repeat(40), title: "Start from the lighthouse" });
const second = card({ sha: "2".repeat(40), title: "Add film grain" });
const grainRoutes = {
  "GET /api/project/branches": () => branchList({ branches: [branchView("main"), branchView("grain")] }),
  "GET /api/project/branches/grain/cards": () => cardsView({ cards: [first, second] }),
  "GET /api/project/branches/grain/thread": () => ({ id: "t2", branch: "grain", parent: "main", shared: 0, revision: 0, entries: [] }),
};

const itemsOf = async (title: string) => {
  await userEvent.click(await screen.findByRole("button", { name: `Actions for ${title}` }));
  return screen.getAllByRole("menuitem").map((item) => item.textContent);
};

test("a card on Main offers Branch and Explore, a card on another branch also offers Integrate into Main", async () => {
  renderStudio(workspaceRoutes({ ...grainRoutes, "GET /api/project/branches/main/cards": () => cardsView({ cards: [first] }) }));
  expect(await itemsOf("Start from the lighthouse")).toEqual(["Branch from here", "Explore from here"]);

  await userEvent.keyboard("{Escape}");
  await userEvent.click(screen.getByRole("link", { name: "grain" }));
  expect(await itemsOf("Start from the lighthouse")).toEqual(["Branch from here", "Explore from here", "Integrate into Main"]);
});

test("Branch from here proposes a name the operator edits, shows the studio's refusal, then opens the new branch with a slash in its name", async () => {
  const made: unknown[] = [];
  const studio = renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/cards": () => cardsView({ cards: [first] }),
      "GET /api/project/branches": () => branchList({ branches: [branchView("main"), ...(made.length > 1 ? [branchView("try/grain")] : [])] }),
      "POST /api/project/branches": async (request) => {
        made.push(await request.json());
        return made.length === 1 ? refusal(409, "branch_exists", "A branch named branch-1111111 already exists.") : branchView("try/grain");
      },
      "GET /api/project/branches/try%2Fgrain/cards": () => cardsView(),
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
    { name: "branch-1111111", from: first.sha, parent: "main" },
    { name: "try/grain", from: first.sha, parent: "main" },
  ]);
  expect(window.location.pathname).toBe("/branch/try/grain");
  expect(studio.calls).toContain("GET /api/project/branches/try%2Fgrain/thread");
});

test("Explore from here on Main makes a branch and leaves its composer filled", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/cards": () => cardsView({ cards: [first] }),
      "GET /api/project/branches": () => branchList({ branches: [branchView("main"), branchView("explore-1111111")] }),
      "POST /api/project/branches": () => branchView("explore-1111111"),
      "GET /api/project/branches/explore-1111111/cards": () => cardsView(),
      "GET /api/project/branches/explore-1111111/thread": () => ({ id: "t2", branch: "explore-1111111", parent: "main", shared: 0, revision: 0, entries: [] }),
    }),
  );
  await userEvent.click(await screen.findByRole("button", { name: "Actions for Start from the lighthouse" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Explore from here" }));
  await userEvent.click(await screen.findByRole("button", { name: "Make branch" }));

  await screen.findByRole("heading", { name: "explore-1111111" });
  expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("Explore from card 1111111. I want to try: ");
});

test("Explore from here on the newest card of a branch stays on that branch and fills its composer", async () => {
  const studio = renderStudio(workspaceRoutes(grainRoutes), { path: "/branch/grain" });
  await userEvent.click(await screen.findByRole("button", { name: "Actions for Add film grain" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Explore from here" }));

  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("Explore from card 2222222. I want to try: ");
  expect(studio.calls).not.toContain("POST /api/project/branches");

  // An older card of the same branch still makes a branch.
  await userEvent.click(screen.getByRole("button", { name: "Actions for Start from the lighthouse" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Explore from here" }));
  expect(await screen.findByRole("dialog", { name: "Explore from here" })).toBeVisible();
});
