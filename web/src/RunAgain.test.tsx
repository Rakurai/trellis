import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";
import { onlyVersionRoute } from "./fakeProposal";

/*
 * Run again beside a failed or interrupted attempt. The wire contract these tests fake, which
 * Pydantic owns:
 *   GET  /api/project/run-config  -> adds `attempts: [{attempt_id, link}]` (every attempt of the version, oldest first),
 *                                    `can_run_again: boolean` (the server's answer) and makes `attempt_id` the latest
 *   GET  /api/project/attempts/{id} -> adds `failed: boolean`: complete with no usable output (A16, PROVISIONAL)
 *   POST /api/project/attempts/{id}/run-again {confirmed_real_render} -> the attempt view of the new attempt, or the 409
 *                                    failure (Confirmation.test.tsx fixes the confirmation that precedes it)
 *
 * The copy is fixed here and awaits the lead's confirmation. On the run config card of the Integration location:
 *   - the status of the latest attempt: "Running", "Interrupted" or "Failed";
 *   - one button, "Run again", present only when the server says `can_run_again`, and no other new action;
 *   - with one attempt the link is "Open result"; with several, each is "Open result of attempt N" (N counts from 1 in
 *     the order given), the latest is also marked by the text "Attempt N (latest)" and the others by "Attempt N";
 *   - a refusal is shown in the studio's own words in an alert and nothing else changes.
 * The result address is read-only: it has no button for any state.
 */

const missing = { slot_id: "output-1", index: 1, status: "missing" };

const attempt = (id: string, over: object = {}) => ({
  attempt_id: id,
  state: "complete",
  failed: true,
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  link: `/results/${id}`,
  conversation_position: { kind: "empty" },
  error_details: { state: "not_recorded" },
  result: { evaluation_version: "ev-1", slots: [missing], checks: {}, evidence: { kind: "unrecorded" }, },
  ...over,
});

const running = (id: string) => attempt(id, { state: "running", failed: false, result: null });
const interrupted = (id: string) => attempt(id, { state: "interrupted", failed: false });

interface State {
  attempts: Record<string, object>;
  order: string[];
  canRunAgain: boolean;
}

const runConfig = (state: State) => ({
  branch: "integration",
  version: "v1sha",
  complete: true,
  problems: [],
  render_count: 1,
  can_approve: false,
  attempt_id: state.order[state.order.length - 1] ?? null,
  attempts: state.order.map((id) => ({ attempt_id: id, link: `/results/${id}` })),
  can_run_again: state.canRunAgain,
});

/** The studio at its network boundary. A Run again it accepts records `next` as the latest attempt. */
function studio(state: State, runAgain: { next?: string; refusal?: { kind: string; message: string } } = {}) {
  const posts: string[] = [];
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project: { name: "lighthouse", path: "/projects/lighthouse", read_only: false, main: { kind: "empty", revision_count: 0 } },
        location: "integration",
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/project/location") return Response.json({ location: "integration" });
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", messages: [] });
    if (path === "/api/project/run-config") return Response.json(runConfig(state));
    const stored = onlyVersionRoute("v1sha", path);
    if (stored) return stored;
    const rerun = path.match(/^\/api\/project\/attempts\/([^/]+)\/run-again$/);
    if (rerun && request.method === "POST") {
      posts.push(rerun[1] ?? "");
      if (runAgain.refusal) return Response.json({ error: runAgain.refusal }, { status: 409 });
      const next = runAgain.next ?? "a2";
      state.attempts[next] = running(next);
      if (!state.order.includes(next)) state.order.push(next);
      state.canRunAgain = false;
      return Response.json(state.attempts[next]);
    }
    const read = path.match(/^\/api\/project\/attempts\/([^/]+)$/);
    if (read && state.attempts[read[1] ?? ""]) return Response.json(state.attempts[read[1] ?? ""]);
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), posts };
}

const card = async () => within(await screen.findByRole("region", { name: "Run config" }));

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

test("a failed latest attempt says Failed and offers Run again beside it, and nothing else", async () => {
  visit("/integration");
  const fake = studio({ attempts: { a1: attempt("a1") }, order: ["a1"], canRunAgain: true });
  render(<App api={fake.api} />);

  const run = await card();
  expect(await run.findByText("Failed")).toBeVisible();
  expect(run.getByRole("button", { name: "Run again" })).toBeEnabled();
  expect(run.getAllByRole("button")).toHaveLength(1);
  expect(run.getByRole("link", { name: "Open result" })).toHaveAttribute("href", "/results/a1");
});

test("an interrupted latest attempt says Interrupted and offers Run again", async () => {
  visit("/integration");
  render(<App api={studio({ attempts: { a1: interrupted("a1") }, order: ["a1"], canRunAgain: true }).api} />);

  const run = await card();
  expect(await run.findByText("Interrupted")).toBeVisible();
  expect(run.getByRole("button", { name: "Run again" })).toBeEnabled();
});

test("choosing Run again asks for the attempt shown, then shows the new running attempt and its link without the button", async () => {
  visit("/integration");
  const fake = studio({ attempts: { a1: attempt("a1") }, order: ["a1"], canRunAgain: true });
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await (await card()).findByRole("button", { name: "Run again" }));
  await user.click(await screen.findByRole("button", { name: "Start the render" }));

  const run = await card();
  expect(await run.findByText(/Running/)).toBeVisible();
  expect(run.queryByRole("button", { name: "Run again" })).toBeNull();
  expect(new Set(fake.posts)).toEqual(new Set(["a1"]));
  expect(run.getByRole("link", { name: "Open result of attempt 1" })).toHaveAttribute("href", "/results/a1");
  expect(run.getByRole("link", { name: "Open result of attempt 2" })).toHaveAttribute("href", "/results/a2");
  expect(run.getByText("Attempt 2 (latest)")).toBeVisible();
  expect(run.getByText("Attempt 1")).toBeVisible();
});

test.each([["a failed attempt the server does not offer Run again for", { a1: attempt("a1") }]])("%s has no Run again and no other action", async (_, attempts) => {
  visit("/integration");
  render(<App api={studio({ attempts, order: ["a1"], canRunAgain: false }).api} />);

  const run = await card();
  expect(await run.findByRole("link", { name: "Open result" })).toBeVisible();
  expect(run.queryAllByRole("button")).toEqual([]);
});

test("a refused Run again is shown in the studio's own words and the card keeps its state", async () => {
  visit("/integration");
  const refusal = { kind: "branch_has_active_attempt", message: "Another run is still running on this branch." };
  const fake = studio({ attempts: { a1: attempt("a1") }, order: ["a1"], canRunAgain: true }, { refusal });
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await (await card()).findByRole("button", { name: "Run again" }));
  await user.click(await screen.findByRole("button", { name: "Start the render" }));

  expect(await (await card()).findByRole("alert")).toHaveTextContent(refusal.message);
  expect(fake.posts).toEqual(["a1"]);
  expect((await card()).getAllByRole("link")).toHaveLength(1);
});
