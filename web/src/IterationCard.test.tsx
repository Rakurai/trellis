import { fireEvent, screen, within } from "@testing-library/react";
import { fileUrl, historyPage, iteration, partialIteration, renderStudio, run, workspaceRoutes } from "./testSupport";

/** The history route answers with `items`, newest first; the card reads each Iteration document as Optimus supplied it. */
const showing = (...items: Record<string, unknown>[]) => renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": () => historyPage(items) }));

const card = async (name: string | RegExp) => within(await screen.findByRole("article", { name }));

test("a finished iteration shows its state, phase, request, edit, workflow path and lesson as the document says", async () => {
  showing(iteration("i2", { change: { summary: "Warmer light", diff: "- cool\n+ warm" }, repairs: ["Node 4 needed an integer"], lesson: "The light changed." }));

  const article = await card("Change i2");

  expect(article.getByText("State: finished")).toBeVisible();
  expect(article.getByText("Phase: recording")).toBeVisible();
  expect(article.getByText("Edit: Warmer light")).toBeVisible();
  expect(article.getByText(/\+ warm/)).toBeVisible();
  expect(article.getByText("Repair 1: Node 4 needed an integer")).toBeVisible();
  expect(article.getByText("Workflow: /projects/portrait/artifacts/i2/workflow.json")).toBeVisible();
  expect(article.getByText("Lesson: The light changed.")).toBeVisible();
  expect(article.queryByText(/^Cause:/)).toBeNull();
  expect(article.queryByRole("button", { name: /open/i })).toBeNull();
});

test("an iteration with no request yet is named by its id, and a running one shows its phase and the proposal reason", async () => {
  showing(iteration("i5", { state: "running", phase: "proposing", ended_at: null, request: null, runs: [], lesson: null, change: null, artifact: null, actions: ["stop"] }), iteration("i4", { state: "running", phase: "executing", ended_at: null, reason: "A cooler key light may help", lesson: null, actions: ["stop"] }));

  const proposing = await card("Iteration i5");
  const executing = await card("Change i4");

  expect(proposing.getByText("State: running")).toBeVisible();
  expect(proposing.getByText("Phase: proposing")).toBeVisible();
  expect(executing.getByText("Phase: executing")).toBeVisible();
  expect(executing.getByText("Reason: A cooler key light may help")).toBeVisible();
  expect(executing.queryByText(/^Lesson:/)).toBeNull();
});

test("a failed iteration keeps its phase and shows its actual cause, and a stopped one its phase and why", async () => {
  showing(
    iteration("i3", { state: "stopped", phase: "executing", error: "Stopped by the operator", lesson: null, actions: [] }),
    iteration("i2", { state: "failed", phase: "scoring", error: "The observer endpoint refused the request", lesson: null, actions: [] }),
  );

  const stopped = await card("Change i3");
  const failed = await card("Change i2");

  expect(failed.getByText("State: failed")).toBeVisible();
  expect(failed.getByText("Phase: scoring")).toBeVisible();
  expect(failed.getByText("Cause: The observer endpoint refused the request")).toBeVisible();
  expect(stopped.getByText("State: stopped")).toBeVisible();
  expect(stopped.getByText("Phase: executing")).toBeVisible();
  expect(stopped.getByText("Cause: Stopped by the operator")).toBeVisible();
});

test("requested samples, realized samples and files appear apart, with the failed sample and its reason and every file", async () => {
  showing(partialIteration("i1"));

  const region = within(within(await screen.findByRole("article", { name: "Change i1" })).getByRole("region", { name: "Run r1" }));

  expect(region.getByText("Requested 2 · Realized 1 · Files 2")).toBeVisible();
  expect(region.getByText("Sample 1: image.png, mask.png")).toBeVisible();
  expect(region.getByText("Sample 2 failed: Node 7 ran out of memory")).toBeVisible();
  expect(region.getByText("Limitation: Only one of two samples finished.")).toBeVisible();
  const image = region.getByRole("img", { name: "image.png" });
  const url = new URL(image.getAttribute("src")!, "http://studio.test");
  expect([url.pathname, url.searchParams.get("path")]).toEqual(["/api/project/items/i1/file", "/projects/portrait/outputs/i1/r1/image.png"]);
  expect(image.getAttribute("src")).toBe(fileUrl("i1", "/projects/portrait/outputs/i1/r1/image.png"));
  expect(region.getByRole("img", { name: "mask.png" })).toBeVisible();
});

test("a false answer, an unavailable one with its reason, empty text, zero and a question never asked each read differently", async () => {
  showing(partialIteration("i1"));

  const region = within(within(await screen.findByRole("article", { name: "Change i1" })).getByRole("region", { name: "Run r1" }));

  expect(region.getByText("image.png · Is the lighthouse visible?: No")).toBeVisible();
  expect(region.getByText("mask.png · Is the lighthouse visible?: Unavailable (Mask)")).toBeVisible();
  expect(region.getByText("image.png · What does it show?: Empty answer")).toBeVisible();
  expect(region.getByText("mask.png · How wide is the image?: 0 pixels")).toBeVisible();
  expect(region.getByText("image.png · How wide is the image?: 1024 pixels")).toBeVisible();
  expect(region.getByText("mask.png · What does it show?: Not asked")).toBeVisible();
  expect(region.getByText("median: 512 (2 of 2 available, 0 missing)")).toBeVisible();
});

test("a missing image says so and leaves the other files and answers visible", async () => {
  showing(partialIteration("i1"));
  const region = within(within(await screen.findByRole("article", { name: "Change i1" })).getByRole("region", { name: "Run r1" }));

  fireEvent.error(region.getByRole("img", { name: "image.png" }));

  expect(await region.findByText("image.png is missing")).toBeVisible();
  expect(region.queryByRole("img", { name: "image.png" })).toBeNull();
  expect(region.getByRole("img", { name: "mask.png" })).toBeVisible();
  expect(region.getByText("image.png · Is the lighthouse visible?: No")).toBeVisible();
  expect(region.getByText("Sample 2 failed: Node 7 ran out of memory")).toBeVisible();
});

test("each additional run shows apart with its own answers, beside Optimus's combined summaries", async () => {
  const second = run("r2", "i2", [{ number: 3, files: ["extra.png"], settings: { seed: 813 } }], {
    answers: [{ question: "width", file: "extra.png", value: 2048 }],
    summaries: [{ summary_id: "median", value: 2048, total: 1, available: 1, missing: 0 }],
  });
  const base = iteration("i2");
  showing({ ...base, runs: [{ ...base.runs[0]!, summaries: [{ summary_id: "median", value: 640, total: 1, available: 1, missing: 0 }] }, second], combined: [{ summary_id: "median", value: 1024, total: 2, available: 2, missing: 0 }] });

  const article = await card("Change i2");

  const first = within(article.getByRole("region", { name: "Run r1" }));
  const extra = within(article.getByRole("region", { name: "Run r2" }));
  expect(first.getByText("median: 640 (1 of 1 available, 0 missing)")).toBeVisible();
  expect(extra.getByText("median: 2048 (1 of 1 available, 0 missing)")).toBeVisible();
  expect(extra.getByText("extra.png · How wide is the image?: 2048 pixels")).toBeVisible();
  expect(within(article.getByRole("region", { name: "Combined" })).getByText("median: 1024 (2 of 2 available, 0 missing)")).toBeVisible();
});

test("an iteration whose rubric asks nothing shows its outputs and lesson and nothing like a score, rank or verdict", async () => {
  const base = iteration("i1", { questions: [], lesson: "The grain survives the upscale." });
  showing({ ...base, runs: [{ ...base.runs[0]!, answers: [] }] });

  const article = await card("Change i1");

  expect(article.getByRole("img", { name: "i1.png" })).toBeVisible();
  expect(article.getByText("Lesson: The grain survives the upscale.")).toBeVisible();
  expect(article.queryByText(/score|rank|verdict|best|winner/i)).toBeNull();
  expect(article.queryByRole("region", { name: "Combined" })).toBeNull();
});

test("an item Trellis could not read is named with the reason, and the other cards still show in their order", async () => {
  showing(iteration("i3"), { kind: "unreadable", id: "i2", message: "started_at: Field required" }, { kind: "unreadable", id: null, message: "not an object" }, iteration("i1"));

  const articles = await screen.findAllByRole("article");

  expect(articles.map((article) => article.getAttribute("aria-label"))).toEqual(["Change i3", "Unreadable item i2", "Unreadable item", "Change i1"]);
  expect(within(articles[1]!).getByText("started_at: Field required")).toBeVisible();
});

test("a history Optimus refuses shows its message, code and the item and run it names, and nothing else is invented", async () => {
  const refused = new Response(
    JSON.stringify({ error: { kind: "record_refused", message: "Node 7 ran out of memory", optimus: { code: "FAILED", category: "", stage: "", guidance: "", iteration: "i1", run: "r1" } } }),
    { status: 422 },
  );
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": () => refused }));

  const alert = await screen.findByRole("alert");

  expect(alert).toHaveTextContent("Node 7 ran out of memory");
  expect(alert).toHaveTextContent("FAILED");
  expect(alert).toHaveTextContent("i1");
  expect(alert).toHaveTextContent("r1");
});
