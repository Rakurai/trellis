import { focusManager } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";
import { experimentEntry, experimentView } from "./recordedFixtures";

/*
 * A run's baseline, abandoned records and a selection that survives a refetch. The wire contract
 * these tests fake, which Pydantic owns, in addition to the ones `RunThreads.test.tsx` documents:
 *   GET /api/project/runs                    each run adds baseline:
 *     { status: "measured", commit, primary_metric, primary_value }   either measure may be null
 *     { status: "not_recorded" }
 *   GET /api/project/runs/{id}/experiments/{commit}   adds abandonment: { reason } or null; the record's own words, never the commit's
 *   GET /api/project/runs/{id}/baseline      { run: { id, branch }, commit, primary_metric, primary_value, image, outputs }
 *                                            or 404 { error: { kind: "baseline_not_found", message } }
 * The copy fixed here: a run's page has a section named "Baseline" before its "Experiments" list. It says "Measured baseline"
 * with "<metric>: <value>" (zero shown as 0.0) and a link to `/runs/<id>/baseline`; or says the start was not measured and
 * shows no measure and no link; or says the run records no baseline. The baseline page shows the commit and an image named
 * "Output of the baseline", or the studio's words. An abandoned experiment says "Abandoned" and "Reason: <recorded reason>";
 * its missing media are explained by the studio's words, and a record with missing media alone never says abandoned. An open
 * experiment shows a "Message subject" naming the run's branch and the experiment's full commit.
 */

const OLDER = { id: "r-older", branch: "clo/experiments/run-20261201-101500" };
const NEWER = { id: "r-newer", branch: "clo/experiments/run-20261203-094500" };
const HEX = (digit: string) => digit.repeat(40);
const MEDIA_WORDS = "The producer recorded no image for this experiment.";

type Baseline =
  | { status: "measured"; commit: string; primary_metric: string | null; primary_value: number | null }
  | { status: "not_recorded" };
type Entry = { commit: string; experiment: string; outcome: string; abandonment?: { reason: string | null }; media?: boolean };
type Run = { id: string; branch: string; baseline: Baseline; experiments: Entry[] };

const ok = (digit: string): Entry => ({ commit: HEX(digit), experiment: `exp-00${digit}`, outcome: "measured" });

function fakeTarget(initial: Run[], options: { baselineResponse?: Response } = {}) {
  const state = { runs: initial };
  let project: unknown = null;
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({ project, location: project ? "integration" : null, open_failure: null, suggested_directory: "/home/me/p" });
    if (path === "/api/projects/open") {
      const { directory } = (await request.json()) as { directory: string };
      project = { name: directory.split("/").pop(), path: directory, read_only: true, main: { kind: "empty", revision_count: 0 } };
      return Response.json(project);
    }
    if (path === "/api/project/conversations/integration") return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    if (path === "/api/project/forks") return Response.json({ forks: [] });
    if (path === "/api/project/runs")
      return Response.json({ runs: state.runs.map((run) => ({ ...run, experiments: run.experiments.map(({ commit, experiment, outcome }) => experimentEntry(commit, experiment, { outcome })) })) });
    const baseline = /^\/api\/project\/runs\/([^/]+)\/baseline$/.exec(path);
    if (baseline) {
      if (options.baselineResponse) return options.baselineResponse.clone();
      const run = state.runs.find((candidate) => candidate.id === baseline[1]);
      if (run?.baseline.status !== "measured")
        return Response.json({ error: { kind: "baseline_not_found", message: "This run records no measured baseline." } }, { status: 404 });
      return Response.json({
        run: { id: run.id, branch: run.branch },
        commit: run.baseline.commit,
        primary_metric: run.baseline.primary_metric,
        primary_value: run.baseline.primary_value,
        image: { status: "available", media_type: "image/png", url: `${path}/image` },
        outputs: [],
      });
    }
    const selected = /^\/api\/project\/runs\/([^/]+)\/experiments\/([^/]+)$/.exec(path);
    if (selected) {
      const run = state.runs.find((candidate) => candidate.id === selected[1]);
      const found = run?.experiments.find((candidate) => candidate.commit === selected[2]);
      if (!run || !found) return Response.json({ error: { kind: "experiment_not_found", message: "No such experiment." } }, { status: 404 });
      const image =
        found.media === false
          ? ({ status: "unavailable", reason: "not_recorded", message: MEDIA_WORDS } as const)
          : ({ status: "available", media_type: "image/png", url: `${path}/image` } as const);
      return Response.json(
        experimentView({
          run: { id: run.id, branch: run.branch },
          commit: found.commit,
          experiment: found.experiment,
          outcome: found.outcome,
          abandonment: found.abandonment ?? null,
          image,
        }),
      );
    }
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), state };
}

async function openAt(path: string, studio: ReturnType<typeof fakeTarget>) {
  window.history.replaceState(null, "", "/");
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));
  await screen.findByRole("navigation", { name: "Project sidebar" });
  window.history.pushState(null, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return { user, main: within(await screen.findByRole("main")) };
}

const measured = (value: number | null, metric: string | null = "weighted_blend"): Baseline => ({
  status: "measured",
  commit: HEX("c"),
  primary_metric: metric,
  primary_value: value,
});

test("a measured baseline is stated apart from the experiments, with its measure, zero included, and a link to it", async () => {
  const { main, user } = await openAt(`/runs/${OLDER.id}`, fakeTarget([{ ...OLDER, baseline: measured(0.0), experiments: [ok("1")] }]));

  const baseline = within(await main.findByRole("region", { name: "Baseline" }));
  expect(baseline.getByText("Measured baseline")).toBeVisible();
  expect(baseline.getByText("weighted_blend: 0.0")).toBeVisible();
  expect(within(main.getByRole("list", { name: "Experiments" })).getAllByRole("listitem")).toHaveLength(1);

  await user.click(baseline.getByRole("link", { name: "Open the baseline" }));
  expect(window.location.pathname).toBe(`/runs/${OLDER.id}/baseline`);
  expect(await main.findByText(HEX("c"))).toBeVisible();
  expect(main.getByText("weighted_blend: 0.0")).toBeVisible();
  expect(main.getByRole("img", { name: "Output of the baseline" })).toHaveAttribute("src", expect.stringContaining(`/api/project/runs/${OLDER.id}/baseline/image`));
});

test("a measured baseline whose record states no measure says so and shows no number", async () => {
  const { main } = await openAt(`/runs/${OLDER.id}`, fakeTarget([{ ...OLDER, baseline: measured(null, null), experiments: [] }]));

  const baseline = within(await main.findByRole("region", { name: "Baseline" }));
  expect(baseline.getByText("The record states no primary measure.")).toBeVisible();
  expect(baseline.queryByText(/\d/)).toBeNull();
});

test("a run with no baseline recorded and no experiments says so and shows an empty experiment list, not an error", async () => {
  const { main } = await openAt(`/runs/${OLDER.id}`, fakeTarget([{ ...OLDER, baseline: { status: "not_recorded" }, experiments: [] }]));

  const baseline = within(await main.findByRole("region", { name: "Baseline" }));
  expect(baseline.getByText("This run records no baseline.")).toBeVisible();
  expect(within(main.getByRole("list", { name: "Experiments" })).queryAllByRole("listitem")).toHaveLength(0);
  expect(main.queryByRole("alert")).toBeNull();
});

test("a baseline address the studio finds no baseline for shows its words, apart from a read that failed", async () => {
  const missing = await openAt(`/runs/${OLDER.id}/baseline`, fakeTarget([{ ...OLDER, baseline: { status: "not_recorded" }, experiments: [] }]));
  expect(await missing.main.findByText("This run records no measured baseline.")).toBeVisible();
  expect(missing.main.queryByRole("img")).toBeNull();
});

test("a baseline read that fails is an error and does not read as a missing baseline", async () => {
  const failed = Response.json({ error: { kind: "main_unreadable", message: "The history could not be read." } }, { status: 409 });
  const { main } = await openAt(`/runs/${OLDER.id}/baseline`, fakeTarget([{ ...OLDER, baseline: measured(0.4), experiments: [] }], { baselineResponse: failed }));

  expect(await main.findByRole("alert")).toHaveTextContent("The history could not be read.");
  expect(main.queryByText("This run records no measured baseline.")).toBeNull();
});

test("an abandoned record says Abandoned with its recorded reason, and its missing media are explained separately", async () => {
  const abandoned: Entry = { ...ok("2"), outcome: "abandoned", abandonment: { reason: "The proposal could not be applied." }, media: false };
  const { main } = await openAt(`/runs/${OLDER.id}/experiments/${abandoned.commit}`, fakeTarget([{ ...OLDER, baseline: measured(0.4), experiments: [abandoned] }]));

  expect(await main.findByText("Abandoned")).toBeVisible();
  expect(main.getByText("Reason: The proposal could not be applied.")).toBeVisible();
  expect(main.getByText(MEDIA_WORDS)).toBeVisible();
  expect(main.queryByRole("img")).toBeNull();
});

test("a record with its media missing and no abandonment does not say abandoned", async () => {
  const lacking: Entry = { ...ok("3"), media: false };
  const { main } = await openAt(`/runs/${OLDER.id}/experiments/${lacking.commit}`, fakeTarget([{ ...OLDER, baseline: measured(0.4), experiments: [lacking] }]));

  expect(await main.findByText(MEDIA_WORDS)).toBeVisible();
  expect(main.queryByText(/abandon/i)).toBeNull();
});

test("runs sharing a branch prefix show their distinct suffix and keep the whole branch as the link's name", async () => {
  const studio = fakeTarget([
    { ...OLDER, baseline: { status: "not_recorded" }, experiments: [] },
    { ...NEWER, baseline: { status: "not_recorded" }, experiments: [] },
  ]);
  await openAt("/", studio);

  for (const run of [OLDER, NEWER]) {
    await waitFor(() => {
      const sidebar = within(screen.getByRole("navigation", { name: "Project sidebar" }));
      const link = sidebar.getByRole("link", { name: run.branch });
      expect(link).toHaveAccessibleName(run.branch);
      expect(link).toHaveAttribute("href", `/runs/${run.id}`);
      expect(within(link).getByText(run.branch.split("/").pop()!)).toBeVisible();
    });
  }
});

test("a refetch that adds an experiment leaves the open experiment, its image and its message subject where they were", async () => {
  const studio = fakeTarget([{ ...OLDER, baseline: measured(0.4), experiments: [ok("1")] }]);
  const { main, user } = await openAt(`/runs/${OLDER.id}/experiments/${HEX("1")}`, studio);
  const subject = within(await main.findByRole("region", { name: "Message subject" }));
  expect(subject.getByText(HEX("1"))).toBeVisible();
  expect(subject.getByText(OLDER.branch)).toBeVisible();
  const source = main.getByRole("img", { name: "Output of exp-001" }).getAttribute("src");

  studio.state.runs = [{ ...OLDER, baseline: measured(0.4), experiments: [ok("1"), ok("2")] }];
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
  await user.click(await main.findByRole("link", { name: "Back to the run" }));

  const list = await main.findByRole("list", { name: "Experiments" });
  await waitFor(() => expect(within(list).getAllByRole("listitem")).toHaveLength(2));
  await user.click(within(list).getByRole("link", { name: /exp-001/ }));

  expect(window.location.pathname).toBe(`/runs/${OLDER.id}/experiments/${HEX("1")}`);
  expect(await main.findByText(HEX("1"))).toBeVisible();
  expect(main.queryByText(HEX("2"))).toBeNull();
  expect(main.getByRole("img", { name: "Output of exp-001" }).getAttribute("src")).toBe(source);
  expect(within(main.getByRole("region", { name: "Message subject" })).getByText(OLDER.branch)).toBeVisible();
});

test("an abandoned record that states no reason says so, apart from its missing media, and shows no image", async () => {
  const abandoned: Entry = { ...ok("2"), outcome: "abandoned", abandonment: { reason: null }, media: false };
  const { main } = await openAt(`/runs/${OLDER.id}/experiments/${abandoned.commit}`, fakeTarget([{ ...OLDER, baseline: measured(0.4), experiments: [abandoned] }]));

  expect(await main.findByText("Abandoned")).toBeVisible();
  expect(main.getByText("The record states no reason.")).toBeVisible();
  expect(main.getByText(MEDIA_WORDS)).toBeVisible();
  expect(main.queryByRole("img")).toBeNull();
});
