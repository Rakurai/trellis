import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";
import { experimentEntry, experimentView } from "./recordedFixtures";

/*
 * The text and evidence a record stored, read through the existing experiment page. The wire contract these
 * tests fake, which Pydantic owns, adds to `GET /api/project/runs/{id}/experiments/{commit}`:
 *   abandonment   { reason: string | null }  the record's own words, null when it states none
 *   hypothesis    the record's own narrative or null; the commit's text is never read
 *   manifest      { failure, prose } as the manifest states them, or null when it cannot be read
 *   outputs[]     each adds evidence { scores, checks, detections, error }, whatever the state of its image
 * The copy fixed here: a control named "Recorded details" opens the manifest's failure and prose as plain
 * text. Each output lists its recorded evidence in a group named "Recorded evidence · <slot>".
 */

const RUN = { id: "r-older", branch: "clo/experiments/run-20261201-101500" };
const COMMIT = "a".repeat(40);
const REASON = 'the <b>sampler</b> change had "no viable" effect & more';
const HYPOTHESIS = 'Swap the <i>scheduler</i>\n<script>window.injected = true</script>';
const PROSE = { note: "manifest <u>note</u>", outputs: { "replica-0/9-0": "render ran out of <em>memory</em>", "replica-1/9-0": "a second replica's error" } };
const FAILURE = { phase: "runtime", code: "node_error", message: "failed on <strong>node 9</strong>", node_id: "9" };
const NO_IMAGE = { status: "unavailable", reason: "missing_file", message: "The record names an image location, but the manifest or the image file is not there." };
const EVIDENCE = {
  scores: { weighted_blend: 0.25 },
  checks: [{ name: "detail <check>", status: "unverified", reason: "analyst_not_configured" }],
  detections: { "hand <box>": "present", face: "absent", glow: "not_judged" },
  error: "render ran out of <em>memory</em>",
};
const EMPTY = { scores: null, checks: [], detections: null, error: null };

function fakeTarget(experiment: Record<string, unknown>) {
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
      return Response.json({ runs: [{ ...RUN, baseline: { status: "not_recorded" }, experiments: [experimentEntry(COMMIT, "exp-002", { outcome: "abandoned", eligible: null })] }] });
    if (path === `/api/project/runs/${RUN.id}/experiments/${COMMIT}`)
      return Response.json({
        ...experimentView({
          run: RUN,
          commit: COMMIT,
          experiment: "exp-002",
          outcome: "abandoned",
          eligible: null,
          hypothesis: HYPOTHESIS,
          abandonment: { reason: REASON },
          manifest: { failure: FAILURE, prose: PROSE },
          image: NO_IMAGE as never,
        }),
        ...experiment,
      });
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

async function openExperiment(experiment: Record<string, unknown>) {
  window.history.replaceState(null, "", "/");
  const view = render(<App api={fakeTarget(experiment)} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));
  await screen.findByRole("navigation", { name: "Project sidebar" });
  window.history.pushState(null, "", `/runs/${RUN.id}/experiments/${COMMIT}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return { main: within(await screen.findByRole("main")), user, view };
}

test("an abandonment reason with spaces and markup is shown as the record states it", async () => {
  const { main, view } = await openExperiment({});

  expect(await main.findByText(`Reason: ${REASON}`)).toBeVisible();
  expect(view.container.querySelector("b")).toBeNull();
});

test("a record that states no abandonment reason says so", async () => {
  const { main } = await openExperiment({ abandonment: { reason: null } });

  expect(await main.findByText("The record states no reason.")).toBeVisible();
});

test("the manifest's failure and prose open as plain text from one control", async () => {
  const { main, user, view } = await openExperiment({});
  const details = await main.findByRole("button", { name: "Recorded details" });
  expect(details).toHaveAttribute("aria-expanded", "false");
  expect(main.queryByText(/failed on/)).toBeNull();

  await user.click(details);

  expect(details).toHaveAttribute("aria-expanded", "true");
  expect(main.getByText(/failed on <strong>node 9<\/strong>/)).toBeVisible();
  expect(main.getByText(/manifest <u>note<\/u>/)).toBeVisible();
  expect(view.container.querySelector("strong, u, em")).toBeNull();
});

test("the record's hypothesis is shown as written, markup uninterpreted, and no commit text is offered", async () => {
  const { main, user, view } = await openExperiment({});

  expect(await main.findByText(/Swap the <i>scheduler<\/i>/)).toBeVisible();
  expect(main.getByText(/<script>window.injected = true<\/script>/)).toBeVisible();
  await user.click(main.getByRole("button", { name: "Recorded details" }));
  expect(main.queryByText("Commit text")).toBeNull();
  expect(view.container.querySelector("script, i")).toBeNull();
  expect((window as { injected?: boolean }).injected).toBeUndefined();
});

test("a record whose manifest cannot be read opens details that say it states no failure or prose", async () => {
  const { main, user } = await openExperiment({ manifest: null });

  await user.click(await main.findByRole("button", { name: "Recorded details" }));

  expect(main.getByText("The manifest states no failure or prose.")).toBeVisible();
  expect(main.queryByText("Manifest prose")).toBeNull();
  expect(main.getByText(/Swap the/)).toBeVisible();
});

test("the evidence of an output is shown with the studio's words when its image is not available", async () => {
  const { main, view } = await openExperiment({
    outputs: [{ replica: 0, node: "9", index: 0, result: "evaluator_failed_without_image", image: NO_IMAGE, evidence: EVIDENCE }],
  });

  const evidence = within(await main.findByRole("group", { name: /^Recorded evidence/ }));
  expect(evidence.getByText("Score weighted_blend: 0.25")).toBeVisible();
  expect(evidence.getByText("Check detail <check>: unverified (analyst_not_configured)")).toBeVisible();
  expect(evidence.getByText("Detection hand <box>: present")).toBeVisible();
  expect(evidence.getByText("Detection face: absent")).toBeVisible();
  expect(evidence.getByText("Detection glow: not_judged")).toBeVisible();
  expect(evidence.getByText("Error: render ran out of <em>memory</em>")).toBeVisible();
  expect(main.getByText(NO_IMAGE.message)).toBeVisible();
  expect(main.queryByRole("img")).toBeNull();
  expect(view.container.querySelector("em, check, box")).toBeNull();
});

test("replicas that share a node and index each list their own error", async () => {
  const { main } = await openExperiment({
    image: { status: "unavailable", reason: "unsupported_layout", message: "Several outputs." },
    outputs: [
      { replica: 0, node: "9", index: 0, result: "scored", image: NO_IMAGE, evidence: { ...EMPTY, error: "error of replica zero" } },
      { replica: 1, node: "9", index: 0, result: "scored", image: NO_IMAGE, evidence: { ...EMPTY, error: "error of replica one" } },
    ],
  });

  const list = await main.findByRole("list", { name: "Outputs" });
  const items = within(list).getAllByRole("listitem");
  expect(within(items[0]!).getByText("Error: error of replica zero")).toBeVisible();
  expect(within(items[0]!).queryByText("Error: error of replica one")).toBeNull();
  expect(within(items[1]!).getByText("Error: error of replica one")).toBeVisible();
});

test("each slot of a record with several outputs lists its own evidence and an output with none lists nothing", async () => {
  const { main } = await openExperiment({
    image: { status: "unavailable", reason: "unsupported_layout", message: "Several outputs." },
    outputs: [
      { replica: 0, node: "9", index: 0, result: "scored", image: NO_IMAGE, evidence: EVIDENCE },
      { replica: 0, node: "9", index: 1, result: "scored", image: NO_IMAGE, evidence: EMPTY },
    ],
  });

  const list = await main.findByRole("list", { name: "Outputs" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(within(items[0]!).getByRole("group", { name: /^Recorded evidence/ })).toBeVisible();
  expect(within(items[0]!).getByText("Score weighted_blend: 0.25")).toBeVisible();
  expect(within(items[1]!).queryByRole("group", { name: /^Recorded evidence/ })).toBeNull();
});
