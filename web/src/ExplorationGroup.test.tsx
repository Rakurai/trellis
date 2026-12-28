import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { exploration, historyPage, iteration, renderStudio, workspaceRoutes } from "./testSupport";

const tries = () => [iteration("t1"), iteration("t2", { state: "failed", phase: "executing", error: "No candidate ran", lesson: null, actions: [] }), iteration("t3")];

const showing = (items: Record<string, unknown>[]) => renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": () => historyPage(items) }));

const triesOf = (article: HTMLElement) => within(article).getAllByRole("article").map((member) => member.getAttribute("aria-label"));

test("an unfinished exploration is one card with its goal, scope, budget and tries nested in the recorded order, each drawn as an iteration", async () => {
  showing([exploration("x1", tries(), { state: "running", phase: "executing", ended_at: null, stop_reason: null, choices: [], actions: ["stop"] })]);

  const article = await screen.findByRole("article", { name: "Exploration x1" });

  expect(within(article).getByText("Goal: Widen the image without losing the lighthouse")).toBeVisible();
  expect(within(article).getByText("Scope: The upscale stage")).toBeVisible();
  expect(within(article).getByText("Budget: 4 tries")).toBeVisible();
  expect(within(article).getByText("State: running")).toBeVisible();
  expect(within(article).getByRole("button", { name: "Tries (3)" })).toHaveAttribute("aria-expanded", "true");
  expect(triesOf(article)).toEqual(["Change t1", "Change t2", "Change t3"]);
  expect(within(within(article).getByRole("article", { name: "Change t2" })).getByText("Cause: No candidate ran")).toBeVisible();
  expect(within(within(article).getByRole("article", { name: "Change t1" })).getByRole("img", { name: "t1.png" })).toBeVisible();
});

test("a finished exploration not yet applied is expanded and shows how the search ended, its target and the assessments as recorded", async () => {
  const assessments = [{ condition: { type: "interpretive", text: "A lighthouse is visible in every image", reference: null }, status: "unmet", reason: "Try 2 has no image" }];
  showing([exploration("x1", tries(), { target: "unmet", assessments, stop_reason: "The budget was spent" })]);

  const article = within(await screen.findByRole("article", { name: "Exploration x1" }));

  expect(article.getByRole("button", { name: "Tries (3)" })).toHaveAttribute("aria-expanded", "true");
  expect(article.getByText("Stop reason: The budget was spent")).toBeVisible();
  expect(article.getByText("Target: unmet")).toBeVisible();
  expect(article.getByText("A lighthouse is visible in every image: unmet (Try 2 has no image)")).toBeVisible();
  expect(article.queryByText(/best|recommended|rank|winner/i)).toBeNull();
});

test("an applied exploration is collapsed to its goal and chosen result on every branch, and opens to every try in order", async () => {
  const applied = exploration("x1", tries(), { selected: "t3", choices: [], actions: [] });
  showing([applied]);

  const article = await screen.findByRole("article", { name: "Exploration x1" });

  expect(within(article).getByText("Goal: Widen the image without losing the lighthouse")).toBeVisible();
  expect(within(article).getByText("Chosen: t3")).toBeVisible();
  expect(within(article).getByRole("button", { name: "Tries (3)" })).toHaveAttribute("aria-expanded", "false");
  expect(within(article).queryByRole("article")).toBeNull();

  await userEvent.click(within(article).getByRole("button", { name: "Tries (3)" }));

  expect(triesOf(article)).toEqual(["Change t1", "Change t2", "Change t3"]);
});

test("the same applied exploration is collapsed on another branch that inherited it", async () => {
  const applied = exploration("x1", tries(), { selected: "t3", choices: [], actions: [] });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => ({
        branches: [
          { name: "main", tip: "a".repeat(40), main: true, integrates: null, running: false, approvable: false },
          { name: "sunrise", tip: "b".repeat(40), main: false, integrates: null, running: false, approvable: false },
        ],
        run: null,
      }),
      "GET /api/project/branches/sunrise/card": () => ({ open: null, last_run: null }),
      "GET /api/project/branches/sunrise/history": () => historyPage([applied], null, "sunrise"),
      "GET /api/project/branches/sunrise/thread": () => ({ id: "t9", branch: "sunrise", parent: null, shared: 0, revision: 0, entries: [] }),
    }),
    { path: "/branch/sunrise" },
  );

  const article = await screen.findByRole("article", { name: "Exploration x1" });

  expect(within(article).getByRole("button", { name: "Tries (3)" })).toHaveAttribute("aria-expanded", "false");
});

test("members are never counted twice: each try is drawn once, inside its exploration, and the history lists only the exploration and the plain card", async () => {
  showing([exploration("x1", tries()), iteration("i1")]);

  const top = await screen.findByRole("article", { name: "Exploration x1" });

  expect(screen.getAllByRole("article")).toHaveLength(1 + 3 + 1);
  expect(screen.getAllByRole("article", { name: "Change t1" })).toHaveLength(1);
  expect(within(top).getByRole("button", { name: "Tries (3)" })).toBeVisible();
  expect(screen.getAllByRole("article", { name: "Change i1" })).toHaveLength(1);
});

const conditions = [
  { type: "mechanical", summary_id: "latency", comparator: "le", threshold: 8, relative: null },
  { type: "mechanical", summary_id: "memory", comparator: "ge", threshold: 0.2, relative: "fractional_reduction" },
  { type: "interpretive", text: "The lighthouse stays visible", reference: "i0" },
];
const assessed = [
  { condition: conditions[1], status: "met", reason: "Memory fell by a quarter" },
  { condition: conditions[2], status: "unmet", reason: "Try 2 has no image" },
];

test("expanding an applied exploration shows its goal, scope, budget, conditions, stop reason, target and assessments with every try", async () => {
  showing([exploration("x1", tries(), { selected: "t3", choices: [], actions: [], conditions, assessments: assessed, target: "unmet", stop_reason: "The goal was reached on try 3" })]);
  const article = await screen.findByRole("article", { name: "Exploration x1" });

  await userEvent.click(within(article).getByRole("button", { name: "Tries (3)" }));

  const group = within(article);
  expect(group.getByText("Goal: Widen the image without losing the lighthouse")).toBeVisible();
  expect(group.getByText("Chosen: t3")).toBeVisible();
  expect(group.getAllByText(/The upscale stage/)[0]).toBeVisible();
  expect(group.getAllByText(/budget.*\b4\b|\b4\b.*tries/i)[0]).toBeVisible();
  expect(group.getAllByText(/The goal was reached on try 3/)[0]).toBeVisible();
  expect(group.getAllByText(/target.*unmet/i)[0]).toBeVisible();
  expect(group.getAllByText(/Memory fell by a quarter/)[0]).toBeVisible();
  expect(group.getAllByText(/Try 2 has no image/)[0]).toBeVisible();
  expect(group.getAllByText(/latency/)[0]).toBeVisible();
  expect(group.getAllByText(/The lighthouse stays visible/)[0]).toBeVisible();
  expect(triesOf(article)).toEqual(["Change t1", "Change t2", "Change t3"]);
});

test("a condition relative to a starting value shows as relative wherever it appears, and an absolute one does not", async () => {
  showing([exploration("x1", tries(), { selected: "t3", choices: [], actions: [], conditions, assessments: assessed })]);
  const article = await screen.findByRole("article", { name: "Exploration x1" });
  await userEvent.click(within(article).getByRole("button", { name: "Tries (3)" }));

  const leaves = (name: RegExp) => within(article).getAllByText((_, element) => element?.children.length === 0 && name.test(element.textContent ?? ""));
  const relative = leaves(/memory/);
  const absolute = leaves(/latency/);

  expect(relative.length).toBeGreaterThanOrEqual(2); // the condition and its assessment
  for (const element of relative) expect(element).toHaveTextContent(/fractional[ _]reduction/i);
  for (const element of absolute) expect(element).not.toHaveTextContent(/fractional|difference/i);
  expect(leaves(/0\.2/).length).toBeGreaterThan(0);
  const reference = leaves(/The lighthouse stays visible/);
  expect(reference.some((element) => /\bi0\b/.test(element.textContent ?? ""))).toBe(true);
});

test("an exploration's own controls show as limits, while it runs and when an applied one is expanded", async () => {
  const controls = { check_retries: 2, deadline_seconds: 600 };
  showing([exploration("x2", tries(), { state: "running", phase: "executing", ended_at: null, stop_reason: null, choices: [], actions: ["stop"], controls }), exploration("x1", tries(), { selected: "t3", choices: [], actions: [], controls })]);
  const running = await screen.findByRole("article", { name: "Exploration x2" });
  const applied = screen.getByRole("article", { name: "Exploration x1" });

  await userEvent.click(within(applied).getByRole("button", { name: "Tries (3)" }));

  for (const group of [within(running), within(applied)]) {
    expect(group.getAllByText(/check_retries/)[0]).toBeVisible();
    expect(group.getAllByText(/\b2\b/)[0]).toBeVisible();
    expect(group.getAllByText(/deadline_seconds/)[0]).toBeVisible();
    expect(group.getAllByText(/\b600\b/)[0]).toBeVisible();
  }
});
