import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { FakeStream, fileUrl, historyPage, iteration, partialIteration, renderStudio, run, workspaceRoutes } from "./testSupport";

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

test("a false answer, an unavailable one with its reason, empty text and zero each read differently, and an absent answer is never called not asked", async () => {
  showing(partialIteration("i1"));

  const region = within(within(await screen.findByRole("article", { name: "Change i1" })).getByRole("region", { name: "Run r1" }));

  expect(region.getByText("image.png · Is the lighthouse visible?: No")).toBeVisible();
  expect(region.getByText("mask.png · Is the lighthouse visible?: Unavailable (Mask)")).toBeVisible();
  expect(region.getByText("image.png · What does it show?: Empty answer")).toBeVisible();
  expect(region.getByText("mask.png · How wide is the image?: 0 pixels")).toBeVisible();
  expect(region.getByText("image.png · How wide is the image?: 1024 pixels")).toBeVisible();
  expect(region.queryByText(/not asked/i)).toBeNull();
  expect(region.getByText("median: 512 (2 of 2 available, 0 missing)")).toBeVisible();
});

/** What the studio's file route answers for a file: Optimus-less, a 404 `output_not_found` for a missing one, anything else for another failure. The card's own request for the file is recorded in `asked`. */
const fileRoute = (answers: () => Response) => {
  const asked: string[] = [];
  const handler = (request: Request) => (asked.push(request.url.replace("http://studio.test", "")), answers());
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => handler(input instanceof Request ? input : new Request(new URL(String(input), "http://studio.test"))));
  return { asked, handler };
};
afterEach(() => vi.unstubAllGlobals());

const missing = () => new Response(JSON.stringify({ error: { kind: "output_not_found", message: "The file is not one this item names." } }), { status: 404 });
const broken = () => new Response("boom", { status: 500 });

const outcomes = [
  ["a file that is missing", missing, /is missing/i, /could not be loaded/i],
  ["a file that fails for another reason", broken, /could not be loaded/i, /is missing/i],
] as const;

test.each(outcomes)("an image that fails to load, asking the file route, says %s as the route answered and leaves the other files and answers visible", async (_, answer, said, notSaid) => {
  const served = fileRoute(answer);
  showing(partialIteration("i1"));
  const region = within(within(await screen.findByRole("article", { name: "Change i1" })).getByRole("region", { name: "Run r1" }));

  fireEvent.error(region.getByRole("img", { name: "image.png" }));

  expect(await region.findByText((_, element) => element?.children.length === 0 && /image\.png/.test(element.textContent ?? "") && said.test(element.textContent ?? ""))).toBeVisible();
  expect(region.queryByText(notSaid)).toBeNull();
  expect(served.asked).toContain(fileUrl("i1", "/projects/portrait/outputs/i1/r1/image.png"));
  expect(region.queryByRole("img", { name: "image.png" })).toBeNull();
  expect(region.getByRole("img", { name: "mask.png" })).toBeVisible();
  expect(region.getByText("image.png · Is the lighthouse visible?: No")).toBeVisible();
  expect(region.getByText("Sample 2 failed: Node 7 ran out of memory")).toBeVisible();
});

test.each(outcomes)("after %s, a refresh that moved the output path tries the file at the new path", async (_, answer, said) => {
  const served = fileRoute(answer);
  const stream = new FakeStream();
  const at = (outputDir: string) => {
    const base = iteration("i1");
    return { ...base, runs: [{ ...base.runs[0]!, output_dir: outputDir }] };
  };
  let current = at("/projects/portrait/outputs/i1/r1");
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": () => historyPage([current]) }), { stream });
  const article = await card("Change i1");
  fireEvent.error(await article.findByRole("img", { name: "i1.png" }));
  expect(await article.findByText(said)).toBeVisible();

  current = at("/projects/portrait/outputs/i1/r1-repaired");
  await act(async () => stream.emit("ready"));

  const image = await article.findByRole("img", { name: "i1.png" });
  expect(image.getAttribute("src")).toBe(fileUrl("i1", "/projects/portrait/outputs/i1/r1-repaired/i1.png"));
  expect(article.queryByText(said)).toBeNull();
  fireEvent.error(image);
  await article.findByText(said);
  expect(served.asked).toContain(fileUrl("i1", "/projects/portrait/outputs/i1/r1-repaired/i1.png"));
});

test("the whole request, every line of a multiline one, shows on the card", async () => {
  showing(iteration("i1", { request: "Warm the key light\nKeep the shadows deep\nLeave the sky alone" }));

  const article = (await screen.findByText(/Leave the sky alone/)).closest("article")!;

  expect(article).toHaveTextContent(/Warm the key light/);
  expect(article).toHaveTextContent(/Keep the shadows deep/);
  expect(article).toHaveTextContent(/Leave the sky alone/);
});

test("the card shows the actual basis, context, inputs, controls, rubric and each sample's settings wherever the document carries them", async () => {
  const base = iteration("i2", {
    previous: "i0",
    context: "Studio portrait lit from the north window",
    inputs: { reference: "/inputs/portrait-reference.png" },
    controls: { steps: 31 },
    questions: [{ question_id: "width", text: "How wide is the image?", kind_id: "width", answer_type: "integer", source: "run", subject_scope: "output", units: "pixels" }],
    summaries: [{ summary_id: "widest", question_id: "width", operation: "fraction", predicate: { comparator: "gte", threshold: 512 } }],
    change: { summary: "Warmer light", diff: "- cool\n+ warm" },
  });
  showing({ ...base, runs: [{ ...base.runs[0]!, samples: [{ number: 1, files: ["i2.png"], settings: { seed: 90731 } }], answers: [] }] });

  const article = await card("Change i2");

  expect(article.getAllByText(/Studio portrait lit from the north window/)[0]).toBeVisible();
  expect(article.getAllByText(/\bi0\b/)[0]).toBeVisible();
  expect(article.getAllByText(/\/inputs\/portrait-reference\.png/)[0]).toBeVisible();
  expect(article.getAllByText(/steps/)[0]).toBeVisible();
  expect(article.getAllByText(/\b31\b/)[0]).toBeVisible();
  expect(article.getAllByText(/How wide is the image\?/)[0]).toBeVisible();
  expect(article.getAllByText(/widest/)[0]).toBeVisible();
  expect(article.getAllByText(/fraction of width \(gte 512\)/)[0]).toBeVisible();
  expect(article.getAllByText(/seed/)[0]).toBeVisible();
  expect(article.getAllByText(/90731/)[0]).toBeVisible();
  expect(article.getAllByText(/Warmer light/)[0]).toBeVisible();
  expect(article.getAllByText(/\+ warm/)[0]).toBeVisible();
});

test("every run, an additional one included, shows its own state and phase beside its own results", async () => {
  const base = iteration("i2");
  const first = { ...base.runs[0]! };
  const second = run("r2", "i2", [{ number: 2, files: ["extra.png"], settings: { seed: 2 } }], { state: "running", phase: "executing" });
  const third = run("r3", "i2", [], { state: "failed", phase: "scoring", error: "The observer endpoint refused the request" });
  showing({ ...base, runs: [first, second, third] });

  const article = await card("Change i2");

  const states = (name: string) => within(article.getByRole("region", { name }));
  expect(states("Run r1").getByText(/finished/i)).toBeVisible();
  expect(states("Run r1").getByText(/recording/i)).toBeVisible();
  expect(states("Run r2").getByText(/running/i)).toBeVisible();
  expect(states("Run r2").getByText(/executing/i)).toBeVisible();
  expect(states("Run r3").getByText(/failed/i)).toBeVisible();
  expect(states("Run r3").getByText(/scoring/i)).toBeVisible();
  expect(states("Run r3").getByText(/The observer endpoint refused the request/)).toBeVisible();
});

test("an answer that has not arrived for a running run is pending, and an absent answer on a finished run reads No answer recorded, never not asked", async () => {
  const base = partialIteration("i1");
  const files = [{ number: 1, files: ["image.png"], settings: { seed: 1 } }];
  const running = run("r2", "i1", files, { state: "running", phase: "executing", answers: [{ question: "width", file: "image.png", value: 1024 }] });
  showing({ ...base, runs: [base.runs[0]!, running] });

  const region = within((await card("Change i1")).getByRole("region", { name: "Run r2" }));

  const pending = region.getByText((_, element) => element?.children.length === 0 && /pending/i.test(element.textContent ?? "") && /What does it show\?/.test(element.textContent ?? ""));
  expect(pending).toBeVisible();
  expect(region.queryByText(/not asked/i)).toBeNull();
  const finished = within(screen.getByRole("region", { name: "Run r1" }));
  expect(finished.queryByText(/not asked/i)).toBeNull();
  expect(finished.queryByText(/pending/i)).toBeNull();
  const none = finished.getByText((_, element) => element?.children.length === 0 && /No answer recorded/.test(element.textContent ?? "") && /What does it show\?/.test(element.textContent ?? ""));
  expect(none).toBeVisible();
  expect(none).toHaveTextContent(/mask\.png/);
});

test("a sample question and an execution question with no answer are pending on a running run and read No answer recorded on a finished one, each beside its own subject", async () => {
  const base = iteration("i3", {
    questions: [
      { question_id: "tone", text: "Is the tone warm?", kind_id: "tone", answer_type: "boolean", source: "vlm", subject_scope: "sample" },
      { question_id: "seconds", text: "How long did it take?", kind_id: "seconds", answer_type: "float", source: "run", subject_scope: "execution", units: "seconds" },
    ],
  });
  const samples = [{ number: 1, files: ["a.png"], settings: {} }];
  const running = run("r1", "i3", samples, { state: "running", phase: "executing", answers: [] });
  const finished = run("r2", "i3", samples, { answers: [{ question: "tone", sample: 1, value: true }] });
  showing({ ...base, runs: [running, finished] });

  const article = await card("Change i3");

  const waiting = within(article.getByRole("region", { name: "Run r1" }));
  expect(waiting.getByText("Sample 1 · Is the tone warm?: Pending")).toBeVisible();
  expect(waiting.getByText("How long did it take?: Pending")).toBeVisible();
  const done = within(article.getByRole("region", { name: "Run r2" }));
  expect(done.getByText("How long did it take?: No answer recorded")).toBeVisible();
  expect(done.queryByText(/Is the tone warm\?: (Pending|No answer recorded)/)).toBeNull();
  expect(done.queryByText(/not asked/i)).toBeNull();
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

test("a supplied input that is a list of paths shows each path on a line of its own in the order given, and a single path shows as before", async () => {
  showing(iteration("i2", { inputs: { reference: "/projects/portrait/attachments/ref.png", images: ["/p/second.png", "/p/first.png", "/p/third.png"] } }));

  const article = await card("Change i2");

  expect(article.getByText("Input reference: /projects/portrait/attachments/ref.png")).toBeVisible();
  expect(article.getAllByText(/^Input images:/).map((line) => line.textContent)).toEqual([
    "Input images: /p/second.png",
    "Input images: /p/first.png",
    "Input images: /p/third.png",
  ]);
  expect(article.queryByText(/\[/)).toBeNull();
});

test.each([
  ["absent", { diff: "- cool\n+ warm" }],
  ["null", { summary: null, diff: "- cool\n+ warm" }],
])("an edit whose summary is %s shows its diff and no summary line", async (_, change) => {
  showing(iteration("i2", { change }));

  const article = await card("Change i2");

  expect(article.getByText(/\+ warm/)).toBeVisible();
  expect(article.queryByText(/^Edit:/)).toBeNull();
});
