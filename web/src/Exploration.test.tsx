import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { explorationDetail, recordCard, recordDetail, recordsPage, renderStudio, tryMember, workspaceRoutes } from "./testSupport";

const GOAL = "Cut the execution time and keep a lighthouse visible in every image.";
const EXPLORATION = "GET /api/project/explorations/opt-4";

/** A history entry for an exploration, as `clo history` returns one: the goal and state, never a change's fields. */
const exploration = (overrides: Record<string, unknown> = {}) =>
  recordCard({
    kind: "optimization_end",
    commit: "c".repeat(40),
    optimization_id: "opt-4",
    state: "finished_unapplied",
    goal: GOAL,
    target: "main",
    reserves_target: true,
    stop_reason: "target_met",
    target_status: "met",
    counts: { completed: 2, abandoned: 1, budget: 6 },
    request: undefined,
    summaries: undefined,
    measurement_status: undefined,
    ...overrides,
  });

const applied = exploration({ kind: "adoption", state: "applied", reserves_target: false, selected_commit: "7".repeat(40) });

const showing = (card: Record<string, unknown>, routes: Parameters<typeof workspaceRoutes>[0] = {}) =>
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/records": () => recordsPage([card]), ...routes }));

const triesOf = (article: HTMLElement) => within(article).getAllByRole("article").map((member) => member.getAttribute("aria-label"));

test("an unapplied exploration is expanded: its goal, target conditions and limits, every try in the recorded order, and how the search ended", async () => {
  showing(exploration(), { [EXPLORATION]: () => explorationDetail() });

  const article = await screen.findByRole("article", { name: "Exploration opt-4" });
  expect(await within(article).findByRole("article", { name: "Try try-5" })).toBeVisible();
  expect(within(article).getByText(GOAL)).toBeVisible();
  expect(within(article).getByRole("button", { name: /Tries/ })).toHaveAttribute("aria-expanded", "true");
  const conditions = within(within(article).getByRole("region", { name: "Target conditions" }));
  expect(conditions.getByText("c-duration: s-duration-median ge 0.25")).toBeVisible();
  expect(conditions.getByText("c-lighthouse: A lighthouse is clearly visible in every image")).toBeVisible();
  const limits = within(within(article).getByRole("region", { name: "Limits" }));
  expect(limits.getByText("Budget: 6")).toBeVisible();
  expect(limits.getByText("model_turns: 40")).toBeVisible();
  expect(triesOf(article)).toEqual(["Try try-5", "Try try-6", "Try try-7"]);
  const ended = within(within(article).getByRole("region", { name: "Search ended" }));
  expect(ended.getByText("Stop reason: target_met")).toBeVisible();
  expect(ended.getByText("Target status: met")).toBeVisible();
  expect(ended.getByText("completed 2 · abandoned 1 · budget 6")).toBeVisible();
  expect(within(article).queryByText(/best|recommended|rank|combined/i)).toBeNull();
});

test("an abandoned try shows its failed stage and reason as recorded, and a completed try its request, hypothesis and measurement status", async () => {
  showing(exploration(), { [EXPLORATION]: () => explorationDetail() });

  const abandoned = within(await screen.findByRole("article", { name: "Try try-6" }));
  expect(abandoned.getByText("Failed stage: execution")).toBeVisible();
  expect(abandoned.getByText("Reason: No attempt produced a runnable candidate within the repair allowance.")).toBeVisible();
  expect(abandoned.getByText("Drop the second stage and upscale the first-stage image.")).toBeVisible();
  const completed = within(screen.getByRole("article", { name: "Try try-5" }));
  expect(completed.getByText("Shrink the first-stage latent.")).toBeVisible();
  expect(completed.getByText("A smaller first-stage latent shortens the run.")).toBeVisible();
  expect(completed.getByText("Measurement: measured")).toBeVisible();
});

test("opening a completed try reads the record detail a change shows", async () => {
  showing(exploration(), {
    [EXPLORATION]: () => explorationDetail(),
    [`GET /api/project/records/${"5".repeat(40)}`]: () => recordDetail({ commit: "5".repeat(40), intervention: "Reduced the first-stage latent size from 1024 to 768." }),
  });

  const member = within(await screen.findByRole("article", { name: "Try try-5" }));
  await userEvent.click(member.getByRole("button", { name: /Details/ }));

  expect(await member.findByText("Reduced the first-stage latent size from 1024 to 768.")).toBeVisible();
});

test("an exploration still running is expanded and shows no stop reason or target status", async () => {
  showing(exploration({ kind: "optimization_start", state: "unfinished", stop_reason: undefined, target_status: undefined, counts: undefined }), {
    [EXPLORATION]: () => explorationDetail({ state: "unfinished", end: null, members: [tryMember()] }),
  });

  const article = await screen.findByRole("article", { name: "Exploration opt-4" });
  expect(await within(article).findByRole("article", { name: "Try try-5" })).toBeVisible();
  expect(within(article).queryByText(/Stop reason|Target status/)).toBeNull();
  expect(within(article).queryByRole("region", { name: "Search ended" })).toBeNull();
});

test("an applied exploration is collapsed to its goal and merged result, and opens to every try even after its branch is gone", async () => {
  const { calls } = showing(applied, {
    [EXPLORATION]: () => explorationDetail({ state: "applied", found_via: "second_parent", reserves_target: false, adoption: { commit: "c".repeat(40), target: "main", selected_commit: "7".repeat(40) } }),
  });

  const article = await screen.findByRole("article", { name: "Exploration opt-4" });
  expect(within(article).getByText(GOAL)).toBeVisible();
  expect(within(article).getByText("Merged result: 7777777")).toBeVisible();
  expect(within(article).getByRole("button", { name: /Tries/ })).toHaveAttribute("aria-expanded", "false");
  expect(within(article).queryByRole("article")).toBeNull();
  expect(calls).not.toContain(EXPLORATION);

  await userEvent.click(within(article).getByRole("button", { name: /Tries/ }));

  expect(await within(article).findByRole("article", { name: "Try try-7" })).toBeVisible();
  expect(triesOf(article)).toEqual(["Try try-5", "Try try-6", "Try try-7"]);
});

test("an exploration that history lists as a start and an end is one card, shown as its latest entry", async () => {
  const start = exploration({ kind: "optimization_start", commit: "a".repeat(40), state: "unfinished", stop_reason: undefined, target_status: undefined, counts: undefined });
  const end = exploration({ commit: "b".repeat(40), state: "finished_unapplied" });
  const change = recordCard({ commit: "d".repeat(40), request: "A plain change" });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([start, end, change]),
      [EXPLORATION]: () => explorationDetail(),
    }),
  );

  const articles = await screen.findAllByRole("article", { name: /^(Exploration|A plain)/ });
  expect(articles.map((article) => article.getAttribute("aria-label"))).toEqual(["Exploration opt-4", "A plain change"]);
  expect(within(articles[0]!).getByText("finished_unapplied")).toBeVisible();
  expect(screen.queryByText("unfinished")).toBeNull();
});

test("an exploration record Optimus refuses says so on its own card, and the other cards still show", async () => {
  const change = recordCard({ commit: "d".repeat(40), request: "A plain change" });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([change, exploration()]),
      [EXPLORATION]: () => new Response(JSON.stringify({ error: { kind: "record_refused", message: "opt-4 is not an optimization Optimus wrote." } }), { status: 404 }),
    }),
  );

  const article = await screen.findByRole("article", { name: "Exploration opt-4" });
  expect(await within(article).findByText("opt-4 is not an optimization Optimus wrote.")).toBeVisible();
  expect(screen.getByRole("article", { name: "A plain change" })).toBeVisible();
});

test("a try that could not be read says so among the tries and the others still show", async () => {
  const unreadable = { status: "unreadable", commit: "6".repeat(40), message: "failed_stage: Field required" };
  showing(exploration(), { [EXPLORATION]: () => explorationDetail({ members: [tryMember(), unreadable, tryMember({ commit: "7".repeat(40), try_id: "try-7", ordinal: 3 })] }) });

  const article = await screen.findByRole("article", { name: "Exploration opt-4" });
  expect(await within(article).findByRole("article", { name: "Unreadable card 6666666" })).toBeVisible();
  expect(within(article).getByText("failed_stage: Field required")).toBeVisible();
  expect(triesOf(article)).toEqual(["Try try-5", "Unreadable card 6666666", "Try try-7"]);
});
