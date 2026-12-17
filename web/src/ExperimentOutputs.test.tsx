import { focusManager } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Every retained output of an external experiment (slice #244, S3.1). The wire contract these tests fake, which Pydantic owns,
 * in addition to the one `RunThreads.test.tsx` documents:
 *   GET /api/project/runs/{id}/experiments/{commit}   adds outputs: [{ replica, node, index, result, image }]
 *     result   the producer's status label as stated (`scored`, `missing`, ...)
 *     image    { status: "available", media_type, url } or { status: "unavailable", reason, message }, the studio's words
 * The copy fixed here: an experiment with several slots lists them in a list named "Outputs", one item per slot in the wire's
 * order, each item naming "Replica R · node N · output I" and its result label. An available slot shows an image named by that
 * label whose source is the slot's own url; any other slot shows the studio's words in the same item and no image.
 */

const RUN = { id: "r-older", branch: "clo/experiments/run-20261201-101500" };
const COMMIT = "a".repeat(40);

type Image = { status: "available"; media_type: string; url: string } | { status: "unavailable"; reason: string; message: string };
type Evidence = { scores: Record<string, number> | null; checks: { name: string; status: string; reason: string | null }[]; detections: { element: string; evidence: string }[]; error: string | null };
type Slot = { replica: number; node: string; index: number; result: string; image: Image; evidence?: Evidence };
const NO_EVIDENCE: Evidence = { scores: null, checks: [], detections: [], error: null };

const available = (replica: number, node: string, index: number): Image => ({
  status: "available",
  media_type: "image/png",
  url: `/api/project/runs/${RUN.id}/experiments/${COMMIT}/outputs/${replica}/${node}/${index}/image`,
});
const MISSING_WORDS = "The producer recorded no image for this output.";
const MISMATCH_WORDS = "This output's image does not match the digest its record states.";

const slots: Slot[] = [
  { replica: 0, node: "9", index: 0, result: "scored", image: available(0, "9", 0) },
  { replica: 0, node: "9", index: 1, result: "missing", image: { status: "unavailable", reason: "missing", message: MISSING_WORDS } },
  { replica: 0, node: "12", index: 0, result: "scored", image: available(0, "12", 0) },
  { replica: 1, node: "9", index: 0, result: "evaluator_failed_with_image", image: available(1, "9", 0) },
  { replica: 1, node: "9", index: 1, result: "scored", image: { status: "unavailable", reason: "mismatched", message: MISMATCH_WORDS } },
  { replica: 1, node: "12", index: 0, result: "scored", image: available(1, "12", 0) },
];

let served: Slot[] = [];

function fakeTarget(outputs: Slot[]) {
  served = outputs;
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
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    if (path === "/api/project/forks") return Response.json({ forks: [] });
    if (path === "/api/project/runs")
      return Response.json({ runs: [{ ...RUN, baseline: { status: "not_recorded" }, experiments: [{ commit: COMMIT, experiment: "exp-001", outcome: "success" }] }] });
    if (path === `/api/project/runs/${RUN.id}/experiments/${COMMIT}`)
      return Response.json({
        run: RUN,
        commit: COMMIT,
        experiment: "exp-001",
        outcome: "success",
        abandonment: null,
        image: { status: "unavailable", reason: "ambiguous", message: "This record holds several outputs." },
        outputs: served.map((slot) => ({ evidence: NO_EVIDENCE, ...slot })),
      });
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

async function openExperiment(outputs: Slot[]) {
  window.history.replaceState(null, "", "/");
  render(<App api={fakeTarget(outputs)} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));
  await screen.findByRole("navigation", { name: "Project sidebar" });
  window.history.pushState(null, "", `/runs/${RUN.id}/experiments/${COMMIT}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return within(await screen.findByRole("main"));
}

/** A stale query refetches when the page becomes visible again. */
function refocus() {
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
}

const label = (slot: Slot) => `Replica ${slot.replica} · node ${slot.node} · output ${slot.index}`;

test("every slot is listed with its identity and result, repeated nodes and indices included", async () => {
  const main = await openExperiment(slots);

  const items = within(await main.findByRole("list", { name: "Outputs" })).getAllByRole("listitem");
  expect(items).toHaveLength(6);
  slots.forEach((slot, position) => {
    expect(items[position]).toHaveTextContent(label(slot));
    expect(items[position]).toHaveTextContent(slot.result);
  });
});

test("each verified slot shows its own image and a missing or unavailable one keeps its item with the studio's words", async () => {
  const main = await openExperiment(slots);

  const items = within(await main.findByRole("list", { name: "Outputs" })).getAllByRole("listitem");
  const sources = items.map((item) => within(item).queryByRole("img", { name: new RegExp(`^${label(slots[items.indexOf(item)]!)}`) })?.getAttribute("src") ?? null);
  const expected = slots.map((slot) => (slot.image.status === "available" ? slot.image.url : null));
  expect(sources).toEqual(expected.map((url) => (url === null ? null : expect.stringContaining(url))));
  expect(new Set(sources.filter((source) => source !== null)).size).toBe(4);

  expect(items[1]).toHaveTextContent(MISSING_WORDS);
  expect(items[4]).toHaveTextContent(MISMATCH_WORDS);
  expect(within(items[1]!).queryByRole("img")).toBeNull();
  expect(within(items[4]!).queryByRole("img")).toBeNull();
});

test("an unavailable slot never takes a neighbor's image", async () => {
  const main = await openExperiment(slots);

  const items = within(await main.findByRole("list", { name: "Outputs" })).getAllByRole("listitem");
  const images = main.getAllByRole("img");
  expect(images).toHaveLength(4);
  expect(within(items[1]!).queryByRole("img")).toBeNull();
  expect(images.map((image) => image.getAttribute("src"))).toEqual(
    [0, 2, 3, 5].map((position) => expect.stringContaining((slots[position]!.image as { url: string }).url)),
  );
});

/* A producer may state one identity twice, and a corrupt slot may state a verified neighbor's node and index. */
const MISMATCH = { status: "unavailable", reason: "identity_mismatch", message: MISMATCH_WORDS } as const;
const repeated: Slot[] = [
  { replica: 0, node: "9", index: 0, result: "scored", image: { ...available(0, "9", 0) } },
  { replica: 0, node: "9", index: 0, result: "scored", image: MISMATCH },
  { replica: 0, node: "9", index: 0, result: "scored", image: MISMATCH },
  { replica: 0, node: "12", index: 0, result: "scored", image: available(0, "12", 0) },
];

test("repeated identities render one distinct item each without a duplicate-key warning", async () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
  try {
    const main = await openExperiment(repeated);

    const items = within(await main.findByRole("list", { name: "Outputs" })).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(main.getAllByRole("img").map((image) => image.getAttribute("src"))).toEqual(
      [0, 3].map((position) => expect.stringContaining((repeated[position]!.image as { url: string }).url)),
    );
    expect(errors.mock.calls.filter((call) => String(call[0]).includes("same key"))).toEqual([]);
  } finally {
    errors.mockRestore();
  }
});

test("a corrupt slot keeps its full slot label but is visibly unverified and keeps its explicit mismatch reason", async () => {
  const main = await openExperiment(repeated);

  const items = within(await main.findByRole("list", { name: "Outputs" })).getAllByRole("listitem");
  expect(items[0]).toHaveTextContent("Replica 0 · node 9 · output 0");
  expect(items[0]).not.toHaveTextContent("Unverified");
  for (const corrupt of [items[1]!, items[2]!]) {
    expect(corrupt).toHaveTextContent("Replica 0 · node 9 · output 0");
    expect(corrupt).toHaveTextContent("Unverified manifest entry · Replica 0 · node 9 · output 0");
    expect(corrupt).toHaveTextContent(MISMATCH_WORDS);
    expect(within(corrupt).queryByRole("img")).toBeNull();
  }
});

test("rerendering with repeated identities changed keeps each item with its own content", async () => {
  const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
  try {
    const main = await openExperiment(repeated);
    await main.findByRole("list", { name: "Outputs" });

    served = [repeated[0]!, repeated[1]!, repeated[3]!, repeated[0]!];
    refocus();

    const itemsNow = () => within(main.getByRole("list", { name: "Outputs" })).getAllByRole("listitem");
    await waitFor(() => expect(within(itemsNow()[2]!).queryByRole("img")).not.toBeNull());
    const items = itemsNow();
    expect(items).toHaveLength(4);
    expect(items[1]).toHaveTextContent(MISMATCH_WORDS);
    expect(within(items[2]!).getByRole("img").getAttribute("src")).toContain(`/${COMMIT}/outputs/0/12/0/image`);
    expect(items[3]).toHaveTextContent("Replica 0 · node 9 · output 0");
    expect(errors.mock.calls.filter((call) => String(call[0]).includes("same key"))).toEqual([]);
  } finally {
    errors.mockRestore();
  }
});
