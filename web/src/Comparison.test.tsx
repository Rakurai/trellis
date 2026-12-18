import { focusManager } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";
import { experimentEntry, experimentView } from "./recordedFixtures";

/*
 * The selected experiment beside its comparison base. The wire contract these tests fake, which
 * Pydantic owns, in addition to the ones `RunThreads.test.tsx` and `ExperimentOutputs.test.tsx` document:
 *   GET /api/project/runs/{id}/experiments/{commit}/comparison[?base=<commit>]
 *     { selected: { commit, experiment },
 *       base: { status: "measured_parent", run, commit, experiment | null, kind, basis: "recorded" }
 *           | { status: "selected", run, commit, experiment | null, kind }
 *           | { status: "unavailable", reason: "unresolved_parent" },
 *       edits: { status: "available", changes: [{ node, class_type, input, change, before, after }] }
 *            | { status: "unavailable", reason: "base_missing" | "source_missing" | "source_unreadable" },
 *       diff: { status: "available", text } | { status: "unavailable", reason: "base_missing" | "diff_too_large" },
 *       measures: [{ name, selected, base }] with each side { status: "measured", value } or { status: "unavailable" },
 *       checks: [{ name, status: "passed" | "failed" | "unverified" }], evidence_ref: string | null }
 * The copy fixed here: a region named "Comparison" holds a select named "Compare with" whose first option is the automatic
 * base; a region "Selected images" and a region "Base images" (its images named "Base image of <experiment>", a multi-slot
 * base in a list named "Base slots"); "Edit summary" and "Source diff" regions; "Measures" and "Checks" regions. An empty change
 * list reads "No workflow edits", a missing base reads in the studio's own words, a measured zero reads `0` and an
 * unmeasured side reads "not measured" beside the measure's name.
 */

const OLDER = { id: "r-older", branch: "clo/experiments/run-20261201-101500" };
const NO_EVIDENCE = { scores: null, checks: [], detections: null, error: null };
const NEWER = { id: "r-newer", branch: "clo/experiments/run-20261203-094500" };
const BASELINE = "d".repeat(40);
const FIRST = "a".repeat(40);
const SECOND = "b".repeat(40);
const OTHER = "c".repeat(40);
const ADVANCED = "e".repeat(40);

const NOT_RECORDED = { status: "not_recorded" } as const;

type Json = Record<string, unknown>;
const image = (url: string) => ({ status: "available", media_type: "image/png", url }) as const;
const entry = (commit: string, experiment: string) => experimentEntry(commit, experiment);
const page = (run: typeof OLDER, commit: string, experiment: string): Json => experimentView({ run, commit, experiment, image: image(`/img/${commit}`) });

const pages: Record<string, Json> = {
  [FIRST]: page(OLDER, FIRST, "exp-001"),
  [SECOND]: page(OLDER, SECOND, "exp-002"),
  [OTHER]: page(NEWER, OTHER, "exp-001"),
};

const compared = (commit: string, experiment: string) => ({ commit, experiment });
const parent = (commit: string, experiment: string | null, kind = "experiment") => ({
  status: "measured_parent",
  run: OLDER,
  commit,
  experiment,
  kind,
  basis: "recorded",
});
const changes = [
  { node: "3", class_type: "KSampler", input: "steps", change: "changed", before: 20, after: 21 },
  { node: "3", class_type: "KSampler", input: "scheduler", change: "added", before: null, after: "karras" },
  { node: "4", class_type: null, input: "ckpt_name", change: "removed", before: "old.safetensors", after: null },
];
const ordinary: Json = {
  selected: compared(SECOND, "exp-002"),
  base: parent(FIRST, "exp-001"),
  edits: { status: "available", changes },
  diff: { status: "available", text: "--- a/surfaces/sampler.yaml\n+++ b/surfaces/sampler.yaml\n-  steps: 20\n+  steps: 21\n" },
  measures: [
    { name: "weighted_blend", selected: { status: "measured", value: 0.7 }, base: { status: "measured", value: 0.5 } },
  ],
  checks: [{ name: "no_text_artifacts", status: "passed" }],
  evidence_ref: null,
};

/** Replies by "<commit>" for the automatic base and "<commit>?base=<base>" for a chosen one. */
let comparisons: Record<string, Json> = {};
let requested: string[] = [];
let runsServed: unknown[] = [];

const runs = (extra: Json[] = []) => [
  { ...OLDER, baseline: { status: "measured", commit: BASELINE, primary_metric: "weighted_blend", primary_value: 0.4 }, experiments: [entry(FIRST, "exp-001"), entry(SECOND, "exp-002"), ...extra] },
  { ...NEWER, baseline: NOT_RECORDED, experiments: [entry(OTHER, "exp-001")] },
];

function fakeTarget() {
  let project: unknown = null;
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const url = new URL(request.url);
    const path = url.pathname;
    if (path === "/api/studio") return Response.json({ project, location: project ? "integration" : null, open_failure: null, suggested_directory: "/home/me/p" });
    if (path === "/api/projects/open") {
      const { directory } = (await request.json()) as { directory: string };
      project = { name: directory.split("/").pop(), path: directory, read_only: true, main: { kind: "empty", revision_count: 0 } };
      return Response.json(project);
    }
    if (path === "/api/project/conversations/integration") return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    if (path === "/api/project/forks") return Response.json({ forks: [] });
    if (path === "/api/project/runs") return Response.json({ runs: runsServed });
    const baseline = path.match(/^\/api\/project\/runs\/([^/]+)\/baseline$/);
    if (baseline) {
      return Response.json({ run: OLDER, commit: BASELINE, primary_metric: "weighted_blend", primary_value: 0.4, image: image(`/img/${BASELINE}`), outputs: [] });
    }
    const comparison = path.match(/^\/api\/project\/runs\/([^/]+)\/experiments\/([0-9a-f]{40})\/comparison$/);
    if (comparison) {
      const base = url.searchParams.get("base");
      requested.push(base === null ? comparison[2]! : `${comparison[2]}?base=${base}`);
      const body = comparisons[base === null ? comparison[2]! : `${comparison[2]}?base=${base}`];
      return body ? Response.json(body) : Response.json({ error: { kind: "base_not_found", message: "No run records a revision with that commit to compare with." } }, { status: 404 });
    }
    const experiment = path.match(/^\/api\/project\/runs\/([^/]+)\/experiments\/([0-9a-f]{40})$/);
    if (experiment && pages[experiment[2]!]) return Response.json(pages[experiment[2]!]);
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

async function openExperiment(commit: string, runId = OLDER.id, search = "") {
  window.history.replaceState(null, "", "/");
  render(<App api={fakeTarget()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));
  await screen.findByRole("navigation", { name: "Project sidebar" });
  window.history.pushState(null, "", `/runs/${runId}/experiments/${commit}${search}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
  const main = within(await screen.findByRole("main"));
  await main.findByRole("region", { name: "Comparison" });
  return { main, user };
}

beforeEach(() => {
  comparisons = { [SECOND]: ordinary };
  requested = [];
  runsServed = runs();
});

/** A stale query refetches when the page becomes visible again. */
function refocus() {
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
}

test("the selected record and its measured parent are named, each with its own image", async () => {
  const { main } = await openExperiment(SECOND);

  const selected = main.getByRole("region", { name: "Selected images" });
  expect(within(selected).getByRole("img", { name: "Output of exp-002" }).getAttribute("src")).toContain(`/img/${SECOND}`);
  expect(selected).toHaveTextContent("exp-002");
  const base = await main.findByRole("region", { name: "Base images" });
  expect(await within(base).findByRole("img", { name: "Base image of exp-001" })).toHaveAttribute("src", expect.stringContaining(`/img/${FIRST}`));
  expect(base).toHaveTextContent("Measured parent");
  expect(base).toHaveTextContent("exp-001");
  expect(base).toHaveTextContent("Basis: recorded by the record itself");
  expect(base).toHaveTextContent(`Commit ${FIRST}`);
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
});

test("a base with several slots keeps each slot, a missing one included, apart from the selected record's own", async () => {
  pages[FIRST] = {
    ...pages[FIRST]!,
    image: { status: "unavailable", reason: "ambiguous", message: "This record holds several outputs." },
    outputs: [
      { replica: 0, node: "9", index: 0, result: "scored", image: image(`/img/${FIRST}/0`), evidence: NO_EVIDENCE },
      { replica: 0, node: "9", index: 1, result: "missing", image: { status: "unavailable", reason: "missing", message: "The producer recorded no image for this output." }, evidence: NO_EVIDENCE },
    ],
  };
  try {
    const { main } = await openExperiment(SECOND);

    const slots = within(await main.findByRole("list", { name: "Base slots" })).getAllByRole("listitem");
    expect(slots).toHaveLength(2);
    expect(within(slots[0]!).getByRole("img", { name: /^Base · Replica 0 · node 9 · output 0/ })).toHaveAttribute("src", expect.stringContaining(`/img/${FIRST}/0`));
    expect(slots[1]).toHaveTextContent("Base · Replica 0 · node 9 · output 1");
    expect(slots[1]).toHaveTextContent("The producer recorded no image for this output.");
    expect(within(slots[1]!).queryByRole("img")).toBeNull();
    expect(main.queryByRole("list", { name: "Outputs" })).toBeNull();
  } finally {
    pages[FIRST] = page(OLDER, FIRST, "exp-001");
  }
});

test("an unresolved measured parent is explained, with the edit summary and diff unavailable beside it and the selected images and measures staying", async () => {
  comparisons = {
    [SECOND]: {
      ...ordinary,
      base: { status: "unavailable", reason: "unresolved_parent" },
      edits: { status: "unavailable", reason: "base_missing" },
      diff: { status: "unavailable", reason: "base_missing" },
      measures: [{ name: "weighted_blend", selected: { status: "measured", value: 0.7 }, base: { status: "unavailable" } }],
    },
  };
  const { main } = await openExperiment(SECOND);

  const base = await main.findByRole("region", { name: "Base images" });
  expect(base).toHaveTextContent("measured parent could not be resolved");
  expect(base).toHaveTextContent("Choose a base");
  expect(within(base).queryByRole("img")).toBeNull();
  expect(within(base).queryByText(/^Commit /)).toBeNull();
  expect(main.getByRole("region", { name: "Edit summary" })).toHaveTextContent("because there is no comparison base");
  expect(main.getByRole("region", { name: "Edit summary" })).not.toHaveTextContent("No workflow edits");
  expect(main.getByRole("region", { name: "Source diff" })).toHaveTextContent("no comparison base");
  expect(within(main.getByRole("region", { name: "Selected images" })).getByRole("img", { name: "Output of exp-002" })).toBeInTheDocument();
  const row = within(main.getByRole("region", { name: "Measures" })).getByRole("row", { name: /weighted_blend/ });
  expect(row).toHaveTextContent("0.7");
  expect(row).toHaveTextContent("not measured");
});

test("an empty change list reads as no workflow edits with an empty diff, never as a missing base", async () => {
  comparisons = { [SECOND]: { ...ordinary, edits: { status: "available", changes: [] }, diff: { status: "available", text: "" } } };
  const { main } = await openExperiment(SECOND);

  const summary = await main.findByRole("region", { name: "Edit summary" });
  expect(summary).toHaveTextContent("No workflow edits");
  expect(summary).not.toHaveTextContent("comparison base");
  const diff = main.getByRole("region", { name: "Source diff" });
  expect(diff).toHaveTextContent("The diff is empty");
  expect(within(diff).queryByRole("button")).toBeNull();
  expect(main.getByRole("region", { name: "Base images" })).toHaveTextContent("Measured parent");
});

test("each source edit lists node, class type, input, change, before and after", async () => {
  const { main } = await openExperiment(SECOND);

  const summary = await main.findByRole("region", { name: "Edit summary" });
  const rows = within(summary).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(3);
  const cells = (row: HTMLElement) => within(row).getAllByRole("cell").map((cell) => cell.textContent);
  expect(cells(rows[0]!)).toEqual(["3", "KSampler", "steps", "changed", "20", "21"]);
  expect(cells(rows[1]!)).toEqual(["3", "KSampler", "scheduler", "added", "none", '"karras"']);
  expect(cells(rows[2]!)).toEqual(["4", "unknown class", "ckpt_name", "removed", '"old.safetensors"', "none"]);
});

test("the diff is offered in an expandable region and shown as text, markup in it left uninterpreted", async () => {
  comparisons = { [SECOND]: { ...ordinary, diff: { status: "available", text: '+  note: "<img src=x onerror=alert(1)><b>bold</b>"\n' } } };
  const { main, user } = await openExperiment(SECOND);

  const diff = await main.findByRole("region", { name: "Source diff" });
  expect(within(diff).queryByText(/onerror/)).toBeNull();
  const toggle = within(diff).getByRole("button", { name: "Show the unified diff" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  await user.click(toggle);

  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const text = await within(diff).findByLabelText("Unified diff text");
  expect(text).toHaveTextContent('+ note: "<img src=x onerror=alert(1)><b>bold</b>"');
  expect(text.querySelector("img, b")).toBeNull();
  expect(text.tagName).toBe("PRE");

  toggle.focus();
  await user.keyboard("{Enter}");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(toggle).toHaveFocus();
});

test("a diff too large to show says so beside the edit summary, which stays, and offers no diff text", async () => {
  comparisons = { [SECOND]: { ...ordinary, diff: { status: "unavailable", reason: "diff_too_large" } } };
  const { main } = await openExperiment(SECOND);

  const diff = await main.findByRole("region", { name: "Source diff" });
  expect(diff).toHaveTextContent("too large to show");
  expect(diff).not.toHaveTextContent("no comparison base");
  expect(within(diff).queryByRole("button")).toBeNull();
  expect(main.queryByLabelText("Unified diff text")).toBeNull();
  const summary = main.getByRole("region", { name: "Edit summary" });
  expect(within(summary).getAllByRole("row").slice(1)).toHaveLength(3);
  expect(summary).not.toHaveTextContent("No edits can be listed");
  expect(main.getByRole("region", { name: "Base images" })).toHaveTextContent("Measured parent");
});

test("a measured zero reads 0 and an unmeasured side keeps the measure's name", async () => {
  comparisons = {
    [SECOND]: {
      ...ordinary,
      measures: [
        { name: "weighted_blend", selected: { status: "measured", value: 0 }, base: { status: "measured", value: 0.5 } },
        { name: "sharpness", selected: { status: "unavailable" }, base: { status: "measured", value: 12 } },
        { name: "prompt_match", selected: { status: "measured", value: 3 }, base: { status: "unavailable" } },
      ],
    },
  };
  const { main } = await openExperiment(SECOND);

  const measures = await main.findByRole("region", { name: "Measures" });
  const rows = within(measures).getAllByRole("row").slice(1);
  const cells = (row: HTMLElement) => within(row).getAllByRole("cell", { hidden: false }).map((cell) => cell.textContent);
  expect(rows.map((row) => [within(row).getByRole("rowheader").textContent, ...cells(row)])).toEqual([
    ["weighted_blend", "0", "0.5"],
    ["sharpness", "not measured", "12"],
    ["prompt_match", "3", "not measured"],
  ]);
});

test("passed, failed and unverified checks are worded, and the evidence reference is plain text", async () => {
  comparisons = {
    [SECOND]: {
      ...ordinary,
      checks: [
        { name: "no_text_artifacts", status: "passed" },
        { name: "subject_in_frame", status: "failed" },
        { name: "palette_matches", status: "unverified" },
      ],
      evidence_ref: "<a href='https://evil.example'>evidence/2026-12-03.json</a>",
    },
  };
  const { main } = await openExperiment(SECOND);

  const checks = await main.findByRole("region", { name: "Checks" });
  const items = within(checks).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual(["passedno_text_artifacts", "failedsubject_in_frame", "unverifiedpalette_matches"]);
  expect(checks).toHaveTextContent("Evidence reference: <a href='https://evil.example'>evidence/2026-12-03.json</a>");
  expect(within(checks).queryByRole("link")).toBeNull();
});

test("the base picker lists this run's own records first and omits the selected record", async () => {
  const { main } = await openExperiment(SECOND);

  const picker = await main.findByRole("combobox", { name: "Compare with" });
  const groups = Array.from(picker.querySelectorAll("optgroup")).map((group) => [group.label, Array.from(group.querySelectorAll("option")).map((option) => option.textContent)]);
  expect(picker.querySelector("option")).toHaveTextContent("Measured parent (automatic)");
  expect(groups).toEqual([
    [OLDER.branch, ["Run baseline", "exp-001 · success"]],
    [NEWER.branch, ["exp-001 · success"]],
  ]);
});

test("choosing a base changes the comparison alone and leaves the selection and message subject, even through refetches and a branch advance", async () => {
  comparisons = {
    [SECOND]: ordinary,
    [`${SECOND}?base=${BASELINE}`]: {
      ...ordinary,
      base: { status: "selected", run: OLDER, commit: BASELINE, experiment: null, kind: "baseline" },
      edits: { status: "available", changes: [{ ...changes[0]!, after: 26 }] },
      diff: { status: "available", text: "+  steps: 26\n" },
    },
  };
  const { main, user } = await openExperiment(SECOND);
  const url = window.location.pathname;
  expect(await main.findByRole("region", { name: "Edit summary" })).toHaveTextContent("21");

  await user.selectOptions(main.getByRole("combobox", { name: "Compare with" }), BASELINE);

  const base = await main.findByRole("region", { name: "Base images" });
  await waitFor(() => expect(base).toHaveTextContent("Selected base"));
  expect(base).toHaveTextContent("Run baseline");
  expect(base).not.toHaveTextContent("Basis:");
  expect(requested).toContain(`${SECOND}?base=${BASELINE}`);
  expect(within(main.getByRole("region", { name: "Edit summary" })).getAllByRole("row")[1]).toHaveTextContent("26");
  expect(window.location.pathname).toBe(url);
  expect(window.location.search).toBe(`?base=${BASELINE}`);
  expect(main.getByRole("heading", { name: "exp-002" })).toBeInTheDocument();
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(OLDER.branch);
  expect(within(main.getByRole("region", { name: "Selected images" })).getByRole("img", { name: "Output of exp-002" })).toBeInTheDocument();

  // The branch advances and the page refetches in the background: the choice, the selection and the subject hold.
  runsServed = runs([entry(ADVANCED, "exp-003")]);
  refocus();
  await waitFor(() => expect(Array.from((main.getByRole("combobox", { name: "Compare with" }) as HTMLSelectElement).options).map((option) => option.value)).toContain(ADVANCED));
  expect(main.getByRole("combobox", { name: "Compare with" })).toHaveValue(BASELINE);
  expect(main.getByRole("region", { name: "Base images" })).toHaveTextContent("Selected base");
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
  expect(main.getByRole("region", { name: "Message subject" })).not.toHaveTextContent(ADVANCED);
  expect(window.location.pathname).toBe(url);

  // Going back to the automatic base restores the measured parent.
  await user.selectOptions(main.getByRole("combobox", { name: "Compare with" }), "Measured parent (automatic)");
  await waitFor(() => expect(main.getByRole("region", { name: "Base images" })).toHaveTextContent("Measured parent"));
});

test("a chosen base the studio cannot find is its words, and the picker stays to choose another", async () => {
  const { main, user } = await openExperiment(SECOND);

  await user.selectOptions(await main.findByRole("combobox", { name: "Compare with" }), OTHER);

  expect(await main.findByText("No run records a revision with that commit to compare with.")).toBeInTheDocument();
  expect(main.getByRole("combobox", { name: "Compare with" })).toHaveValue(OTHER);
  expect(within(main.getByRole("region", { name: "Selected images" })).getByRole("img", { name: "Output of exp-002" })).toBeInTheDocument();
});

const CHOSEN: Json = {
  ...ordinary,
  base: { status: "selected", run: OLDER, commit: BASELINE, experiment: null, kind: "baseline" },
  edits: { status: "available", changes: [{ ...changes[0]!, after: 26 }] },
};

test("a link that carries a base opens that comparison with no prior state, and the automatic base is never asked for", async () => {
  comparisons = { [`${SECOND}?base=${BASELINE}`]: CHOSEN };
  const { main } = await openExperiment(SECOND, OLDER.id, `?base=${BASELINE}`);

  const base = await main.findByRole("region", { name: "Base images" });
  expect(base).toHaveTextContent("Selected base");
  expect(base).toHaveTextContent("Run baseline");
  expect(main.getByRole("combobox", { name: "Compare with" })).toHaveValue(BASELINE);
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
  expect(requested).toEqual([`${SECOND}?base=${BASELINE}`]);
});

test("back and forward restore each base choice and leave the selected experiment and message subject alone", async () => {
  comparisons = { [SECOND]: ordinary, [`${SECOND}?base=${BASELINE}`]: CHOSEN };
  const { main, user } = await openExperiment(SECOND);
  const path = window.location.pathname;
  const base = () => main.getByRole("region", { name: "Base images" });
  await waitFor(() => expect(base()).toHaveTextContent("Measured parent"));

  await user.selectOptions(main.getByRole("combobox", { name: "Compare with" }), BASELINE);
  await waitFor(() => expect(base()).toHaveTextContent("Selected base"));
  expect(window.location.search).toBe(`?base=${BASELINE}`);

  act(() => window.history.back());
  await waitFor(() => expect(base()).toHaveTextContent("Measured parent"));
  expect(window.location.search).toBe("");
  expect(main.getByRole("combobox", { name: "Compare with" })).toHaveValue("");

  act(() => window.history.forward());
  await waitFor(() => expect(base()).toHaveTextContent("Selected base"));
  expect(main.getByRole("combobox", { name: "Compare with" })).toHaveValue(BASELINE);

  expect(window.location.pathname).toBe(path);
  expect(main.getByRole("heading", { name: "exp-002" })).toBeInTheDocument();
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
});

test("a base that no longer resolves shows its absence and falls back to neither the measured parent nor another result", async () => {
  const gone = "9".repeat(40);
  comparisons = { [SECOND]: ordinary };
  const { main } = await openExperiment(SECOND, OLDER.id, `?base=${gone}`);

  expect(await main.findByText("The chosen base is not available")).toBeInTheDocument();
  expect(main.getByText("No run records a revision with that commit to compare with.")).toBeInTheDocument();
  const region = main.getByRole("region", { name: "Base images" });
  expect(region).not.toHaveTextContent("Measured parent");
  expect(within(region).queryByRole("img")).toBeNull();
  expect(main.queryByRole("region", { name: "Edit summary" })).toBeNull();
  expect(main.queryByRole("region", { name: "Measures" })).toBeNull();
  expect(main.getByRole("combobox", { name: "Compare with" })).toHaveValue(gone);
  expect(requested).toEqual([`${SECOND}?base=${gone}`]);
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
  expect(within(main.getByRole("region", { name: "Selected images" })).getByRole("img", { name: "Output of exp-002" })).toBeInTheDocument();
});

/** Opens an abandoned `SECOND` that still holds the given media, through the same path as any other record. */
async function openAbandoned(media: Json, search = "") {
  pages[SECOND] = { ...pages[SECOND]!, outcome: "abandoned", abandonment: { reason: "no_viable_change" }, ...media };
  try {
    return await openExperiment(SECOND, OLDER.id, search);
  } finally {
    pages[SECOND] = page(OLDER, SECOND, "exp-002");
  }
}

test("an abandoned record without media states its reason and no-image words and is still set beside its base", async () => {
  const { main } = await openAbandoned({ image: { status: "unavailable", reason: "missing", message: "No media were recorded." } });

  expect(await main.findByText("Reason: no_viable_change")).toBeInTheDocument();
  const selected = within(main.getByRole("region", { name: "Selected images" }));
  expect(selected.queryByRole("img")).toBeNull();
  expect(selected.getByText(/no media|no image/i)).toBeInTheDocument();
  const base = within(await main.findByRole("region", { name: "Base images" }));
  expect(await base.findByRole("img", { name: "Base image of exp-001" })).toBeInTheDocument();
  expect(main.getByRole("combobox", { name: "Compare with" })).toBeInTheDocument();
  expect(main.getByRole("region", { name: "Message subject" })).toHaveTextContent(SECOND);
});

test("an abandoned record that retained an image keeps it inspectable and shows an empty tree diff as empty", async () => {
  comparisons = { [SECOND]: { ...ordinary, edits: { status: "available", changes: [] }, diff: { status: "available", text: "" } } };
  const { main } = await openAbandoned({});

  expect(await main.findByText("Reason: no_viable_change")).toBeInTheDocument();
  expect(await within(main.getByRole("region", { name: "Selected images" })).findByRole("img", { name: "Output of exp-002" })).toHaveAttribute("src", `/img/${SECOND}`);
  expect(await within(main.getByRole("region", { name: "Base images" })).findByRole("img", { name: "Base image of exp-001" })).toBeInTheDocument();
  expect(await main.findByText(/No workflow edits/)).toBeInTheDocument();
  expect(main.getByText(/The diff is empty/)).toBeInTheDocument();
  expect(main.queryByRole("button", { name: "Show the unified diff" })).toBeNull();
});

test("an operator-selected base applies to an abandoned record and leaves its selection alone", async () => {
  comparisons = { [SECOND]: ordinary, [`${SECOND}?base=${OTHER}`]: { ...ordinary, base: { status: "selected", run: NEWER, commit: OTHER, experiment: "exp-001", kind: "experiment" } } };
  const { main, user } = await openAbandoned({});

  await user.selectOptions(await main.findByRole("combobox", { name: "Compare with" }), OTHER);

  expect(await main.findByText("Selected base")).toBeInTheDocument();
  expect(window.location.search).toBe(`?base=${OTHER}`);
  expect(window.location.pathname).toBe(`/runs/${OLDER.id}/experiments/${SECOND}`);
  expect(main.getByText("Reason: no_viable_change")).toBeInTheDocument();
});

test("the producer's measured parent is named by its full commit, in full even when another record is its Git neighbour", async () => {
  const { main } = await openExperiment(SECOND);

  const base = await main.findByRole("region", { name: "Base images" });
  expect(await within(base).findByText(`Commit ${FIRST}`)).toBeVisible();
  expect(within(base).queryByText(`Commit ${FIRST.slice(0, 12)}`)).toBeNull();
  expect(base).not.toHaveTextContent(/derived|inferred/i);
});

test("workflow edits are shown beside a record that states no hypothesis or lesson, which does not read as no edits", async () => {
  const { main } = await openExperiment(SECOND);

  expect(await main.findByText("No hypothesis recorded")).toBeVisible();
  expect(main.getByText("No lesson recorded")).toBeVisible();
  const summary = main.getByRole("region", { name: "Edit summary" });
  expect(within(summary).getAllByRole("row").slice(1)).toHaveLength(3);
  expect(summary).not.toHaveTextContent("No workflow edits");
});

test("an unverified check is worded unverified and never as failed", async () => {
  comparisons = { [SECOND]: { ...ordinary, checks: [{ name: "palette_matches", status: "unverified" }] } };
  const { main } = await openExperiment(SECOND);

  const checks = await main.findByRole("region", { name: "Checks" });
  expect(within(checks).getByText("unverified")).toBeVisible();
  expect(within(checks).queryByText(/failed/i)).toBeNull();
});

test("a measured zero and a missing value differ in the comparison's measures", async () => {
  comparisons = {
    [SECOND]: { ...ordinary, measures: [{ name: "weighted_blend", selected: { status: "measured", value: 0 }, base: { status: "unavailable" } }] },
  };
  const { main } = await openExperiment(SECOND);

  const row = within(await main.findByRole("region", { name: "Measures" })).getByRole("row", { name: /weighted_blend/ });
  expect(within(row).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["0", "not measured"]);
});
