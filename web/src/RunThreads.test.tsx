import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Browsing an Optimus target (slice #234, S1.1 to S1.3). The wire contract these tests fake, which Pydantic owns:
 *   GET /api/project/runs                                   { runs: [{ id, branch, experiments: [{ commit, experiment, outcome }] }] }
 *   GET /api/project/runs/{id}/experiments/{commit}         { run: { id, branch }, commit, experiment, outcome, image }
 *   Slice #248 adds `baseline` to each run (see RunBaseline.test.tsx) and `abandonment: null` to each experiment.
 *     image                                                 { status: "available", media_type, url }
 *                                                           or { status: "unavailable", reason, message }, the studio's words
 * The copy fixed here: the sidebar lists run threads in a list named "Runs", each a link named by its branch to
 * `/runs/<id>`. A run's page lists its experiments in a list named "Experiments", each a link whose name holds the
 * experiment id the record states (`exp-001`, which repeats in every run) and its recorded outcome, going to
 * `/runs/<id>/experiments/<commit>`. An experiment's page shows its full commit identifier and its outcome, and either
 * an image named "Output of <experiment id>" whose source is the studio's url, or the studio's words for why there is
 * none. The outcome is the producer's own label (`success`, `revise`, `abandoned`), shown as stated. A thread needs no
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
    experiments: [1, 2, 3].map((number) => ({
      commit: commit("a", number),
      experiment: experimentId(number),
      outcome: number === 2 ? "revise" : "success",
    })),
  },
  {
    ...NEWER,
    baseline: NOT_RECORDED,
    experiments: [1, 2].map((number) => ({ commit: commit("b", number), experiment: experimentId(number), outcome: "success" })),
  },
];

type Image = { status: "available"; media_type: string; url: string } | { status: "unavailable"; reason: string; message: string };

function fakeTarget(images: Record<string, Image> = {}) {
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
      return Response.json({ run: { id: run.id, branch: run.branch }, ...found, abandonment: null, image, message: "", manifest: null, outputs: [] });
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
  expect(main.getByText("success")).toBeVisible();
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
  expect(main.getByText("revise")).toBeVisible();
  expect(main.getByText(words)).toBeVisible();
  expect(main.queryByRole("img", { name: "Output of exp-002" })).toBeNull();
});
