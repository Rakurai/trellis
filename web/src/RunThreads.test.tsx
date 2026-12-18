import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";
import type { components } from "./api/schema";
import { experimentEntry, experimentView, measured, notMeasured } from "./recordedFixtures";

/*
 * Browsing an Optimus target. The wire contract these tests fake, which Pydantic owns:
 *   GET /api/project/runs                                   { runs: [{ id, branch, experiments: [{ commit, experiment, outcome, eligible }] }] }
 *   GET /api/project/runs/{id}/experiments/{commit}         { run: { id, branch }, commit, experiment, outcome, image }
 *   Each run also has `baseline` (see RunBaseline.test.tsx) and each experiment `abandonment: null`.
 *     image                                                 { status: "available", media_type, url }
 *                                                           or { status: "unavailable", reason, message }, the studio's words
 * The copy fixed here: the sidebar lists run threads in a list named "Runs", each a link named by its branch to
 * `/runs/<id>`. A run's page lists its experiments in a list named "Experiments", each a link whose name holds the
 * experiment id the record states (`exp-001`, which repeats in every run) and its recorded outcome, going to
 * `/runs/<id>/experiments/<commit>`. An experiment's page shows its full commit identifier and its outcome, and either
 * an image named "Output of <experiment id>" whose source is the studio's url, or the studio's words for why there is
 * none. The outcome is the producer's own label (`measured` or `abandoned`), shown as stated. A thread needs no
 * conversation to be listed.
 */

const OLDER = { id: "r-older", branch: "clo/experiments/run-20261201-101500" };
const NEWER = { id: "r-newer", branch: "clo/experiments/run-20261203-094500" };
const commit = (run: string, number: number) => `${run === "a" ? "a" : "b"}${String(number).repeat(39)}`;
const experimentId = (number: number) => `exp-${String(number).padStart(3, "0")}`;

const NOT_RECORDED = { status: "not_recorded" } as const;
const runs = [
  {
    ...OLDER,
    baseline: NOT_RECORDED,
    // B (exp-002) is measured and not eligible, between the eligible A and C.
    experiments: [1, 2, 3].map((number) =>
      experimentEntry(commit("a", number), experimentId(number), { outcome: "measured", eligible: number !== 2 }),
    ),
  },
  {
    ...NEWER,
    baseline: NOT_RECORDED,
    experiments: [experimentEntry(commit("b", 1), experimentId(1)), experimentEntry(commit("b", 2), experimentId(2), { eligible: null })],
  },
];

type Image = components["schemas"]["ExperimentView"]["image"];
type Detail = Partial<components["schemas"]["ExperimentView"]>;

function fakeTarget(images: Record<string, Image> = {}, details: Record<string, Detail> = {}) {
  let project: unknown = null;
  const requested: string[] = [];
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    requested.push(path);
    if (path === "/api/studio")
      return Response.json({
        project,
        location: project ? "integration" : null,
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/projects/open") {
      const { directory } = (await request.json()) as { directory: string };
      project = { name: directory.split("/").pop(), path: directory, read_only: true, main: { kind: "empty", revision_count: 0 } };
      return Response.json(project);
    }
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    if (path === "/api/project/forks") return Response.json({ forks: [] });
    if (path === "/api/project/runs") return Response.json({ runs });
    const selected = /^\/api\/project\/runs\/([^/]+)\/experiments\/([^/]+)$/.exec(path);
    if (selected) {
      const run = runs.find((candidate) => candidate.id === selected[1]);
      const found = run?.experiments.find((candidate) => candidate.commit === selected[2]);
      if (!run || !found) return Response.json({ error: { kind: "experiment_not_found", message: "No such experiment." } }, { status: 404 });
      const image = images[found.commit] ?? { status: "available", media_type: "image/png", url: `${path}/image` };
      return Response.json(experimentView({ run: { id: run.id, branch: run.branch }, ...found, image, ...details[found.commit] }));
    }
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), requested };
}

async function openTarget(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));
  return within(await screen.findByRole("navigation", { name: "Project sidebar" }));
}

test("an opened target lists each run branch as a thread, with no conversation needed", async () => {
  window.history.replaceState(null, "", "/");
  const studio = fakeTarget();
  render(<App api={studio.api} />);

  const sidebar = await openTarget(userEvent.setup());

  const list = await sidebar.findByRole("list", { name: "Runs" });
  const links = within(list).getAllByRole("link");
  expect(links.map((link) => link.textContent)).toEqual([OLDER.branch, NEWER.branch]);
  expect(links.map((link) => link.getAttribute("href"))).toEqual([`/runs/${OLDER.id}`, `/runs/${NEWER.id}`]);
});

test("selecting the older run and an earlier experiment shows that commit, outcome and image, not the newest run's", async () => {
  window.history.replaceState(null, "", "/");
  const studio = fakeTarget();
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  const sidebar = await openTarget(user);

  await user.click(await sidebar.findByRole("link", { name: OLDER.branch }));
  const experiments = await screen.findByRole("list", { name: "Experiments" });
  expect(within(experiments).getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual(
    [1, 2, 3].map((number) => `/runs/${OLDER.id}/experiments/${commit("a", number)}`),
  );
  await user.click(within(experiments).getByRole("link", { name: /exp-001/ }));

  const main = within(await screen.findByRole("main"));
  expect(await main.findByText(commit("a", 1))).toBeVisible();
  expect(main.queryByText(commit("b", 1))).toBeNull();
  expect(main.getByText("measured")).toBeVisible();
  expect(main.getByRole("img", { name: "Output of exp-001" })).toHaveAttribute(
    "src",
    expect.stringContaining(`/api/project/runs/${OLDER.id}/experiments/${commit("a", 1)}/image`),
  );
  expect(window.location.pathname).toBe(`/runs/${OLDER.id}/experiments/${commit("a", 1)}`);
  expect(studio.requested.filter((path) => path.includes(`/runs/${NEWER.id}/`))).toEqual([]);
});

test("an experiment without a retained image stays visible and the studio's explanation takes the image's place", async () => {
  const words = "This experiment's record does not name where its image was kept.";
  window.history.replaceState(null, "", "/");
  const studio = fakeTarget({ [commit("a", 2)]: { status: "unavailable", reason: "not_recorded", message: words } });
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  await openTarget(user);

  window.history.pushState(null, "", `/runs/${OLDER.id}/experiments/${commit("a", 2)}`);
  window.dispatchEvent(new PopStateEvent("popstate"));

  const main = within(await screen.findByRole("main"));
  expect(await main.findByText(commit("a", 2))).toBeVisible();
  expect(main.getByText("measured")).toBeVisible();
  expect(main.getByText(words)).toBeVisible();
  expect(main.queryByRole("img", { name: "Output of exp-002" })).toBeNull();
});

async function openRun(studio: ReturnType<typeof fakeTarget>, runId: string, search = "") {
  window.history.replaceState(null, "", "/");
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  await openTarget(user);
  window.history.pushState(null, "", `/runs/${runId}${search}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return { user, main: within(await screen.findByRole("main")) };
}

test("an ineligible experiment is listed in its place between its neighbours, outcome and eligibility as separate statements", async () => {
  const { main } = await openRun(fakeTarget(), OLDER.id);

  const items = within(await main.findByRole("list", { name: "Experiments" })).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "exp-001measuredeligible",
    "exp-002measurednot eligible",
    "exp-003measuredeligible",
  ]);
  expect(within(items[1]!).getByText("measured")).toBeVisible();
  expect(within(items[1]!).getByText("not eligible")).toBeVisible();
  expect(within(items[1]!).getByRole("link")).toHaveAttribute("href", `/runs/${OLDER.id}/experiments/${commit("a", 2)}`);
});

test("an experiment whose record states no eligibility is worded as unknown, not as not eligible", async () => {
  const { main } = await openRun(fakeTarget(), NEWER.id);

  const second = within(await main.findByRole("link", { name: /exp-002/ }));
  expect(second.getByText("eligibility not stated")).toBeVisible();
  expect(second.queryByText("not eligible")).toBeNull();
  expect(within(await main.findByRole("link", { name: /exp-001/ })).getByText("eligible")).toBeVisible();
});

test("selecting the ineligible experiment opens it like any other, with its eligibility beside its outcome", async () => {
  const { main, user } = await openRun(fakeTarget(), OLDER.id);

  await user.click(await main.findByRole("link", { name: /exp-002/ }));

  expect(await main.findByText(commit("a", 2))).toBeVisible();
  expect(window.location.pathname).toBe(`/runs/${OLDER.id}/experiments/${commit("a", 2)}`);
  expect(main.getByText("not eligible")).toBeVisible();
  expect(main.getByText("measured")).toBeVisible();
  expect(main.getByRole("img", { name: "Output of exp-002" })).toBeInTheDocument();
});

async function openDetail(details: Detail, number = 1) {
  window.history.replaceState(null, "", "/");
  const studio = fakeTarget({}, { [commit("a", number)]: details });
  render(<App api={studio.api} />);
  await openTarget(userEvent.setup());
  window.history.pushState(null, "", `/runs/${OLDER.id}/experiments/${commit("a", number)}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return within(await screen.findByRole("main"));
}

test("the hypothesis and lesson a record states are shown as written", async () => {
  const main = await openDetail({ hypothesis: "A <b>lower</b> step count\nkeeps detail.", lesson: "It lost the glow." });

  const hypothesis = within(await main.findByRole("region", { name: "Hypothesis" }));
  expect(hypothesis.getByText(/A <b>lower<\/b> step count/)).toBeVisible();
  expect(within(main.getByRole("region", { name: "Lesson" })).getByText("It lost the glow.")).toBeVisible();
  expect(main.queryByText("No hypothesis recorded")).toBeNull();
  expect(main.queryByText("No lesson recorded")).toBeNull();
});

test("a record with no hypothesis or lesson says so plainly and never reads as no edits", async () => {
  const main = await openDetail({});

  expect(await main.findByText("No hypothesis recorded")).toBeVisible();
  expect(main.getByText("No lesson recorded")).toBeVisible();
  expect(main.queryByText(/no edits|no workflow edits/i)).toBeNull();
});

test("the metrics table lists before and after for every name, a finite zero as 0 and a missing value as not measured", async () => {
  const main = await openDetail({
    metrics: [
      { name: "weighted_blend", before: measured(0.5), after: measured(0) },
      { name: "sharpness", before: notMeasured, after: measured(0.25) },
      { name: "glow", before: measured(1), after: notMeasured },
    ],
  });

  const table = within(await main.findByRole("table", { name: "Recorded metrics" }));
  const row = (name: string) => within(table.getByRole("row", { name: new RegExp(name) }));
  expect(row("weighted_blend").getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["0.5", "0"]);
  expect(row("sharpness").getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["not measured", "0.25"]);
  expect(row("glow").getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["1", "not measured"]);
  expect(table.getAllByRole("columnheader").map((heading) => heading.textContent)).toEqual(["Metric", "Before", "After"]);
});

test("a record that states no metric says so instead of showing an empty table", async () => {
  const main = await openDetail({});

  expect(await main.findByText("This record states no metrics.")).toBeVisible();
  expect(main.queryByRole("table", { name: "Recorded metrics" })).toBeNull();
});

test("a long narrative and many metrics sit in keyboard-reachable bounded boxes, the narrative above the comparison and the metrics table after it", async () => {
  const long = "A long recorded hypothesis. ".repeat(200);
  const metrics = Array.from({ length: 60 }, (_, number) => ({ name: `metric_${number}`, before: measured(number), after: notMeasured }));
  const main = await openDetail({ hypothesis: long, metrics });

  const text = await main.findByRole("group", { name: "Hypothesis text" });
  expect(text).toHaveAttribute("tabindex", "0");
  expect(text).toHaveStyle({ overflow: "auto" });
  const table = main.getByRole("table", { name: "Recorded metrics" });
  expect(table.closest("[tabindex='0']")).not.toBeNull();
  expect(within(table).getAllByRole("row")).toHaveLength(61);
  const comparison = main.getByRole("region", { name: "Comparison" });
  expect(text.compareDocumentPosition(comparison) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(comparison.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});
