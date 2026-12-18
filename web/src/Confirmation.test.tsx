import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * The real-render confirmation (live baseline slice 2, R1 and R2). The wire contract these tests fake, which Pydantic
 * owns:
 *   POST /api/project/approvals {version, confirmed_real_render}                    -> the attempt view
 *   POST /api/project/attempts/{id}/run-again {confirmed_real_render}               -> the attempt view
 * The flag is true exactly when the operator confirmed after the disclosure; the interface sends no request at all
 * before that.
 *
 * The copy is fixed here. Choosing "Approve and go" or "Run again" opens a dialog named "Start a real render?" that says
 * "This run makes one real render through comfy-opt and ComfyUI." and offers two buttons, "Start the render" and
 * "Cancel". Cancel and Escape close it, send nothing, and return focus to the button that opened it. Nothing else on the
 * Integration location or the result address starts a render.
 */

const attempt = (id: string, over: object = {}) => ({
  attempt_id: id,
  state: "running",
  failed: false,
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  progress: { completed: 0, total: 1 },
  link: `/results/${id}`,
  conversation_position: { kind: "unknown" },
  error_details: { state: "not_recorded" },
  result: null,
  ...over,
});

const failedAttempt = attempt("a1", {
  state: "complete",
  failed: true,
  progress: null,
  result: {
    evaluation_version: "ev-1",
    slots: [{ slot_id: "output-1", index: 1, status: "missing" }],
    verdicts: [],
    evidence: { kind: "unrecorded" },
    qualification: { qualifies: false, reasons: [] },
  },
});

function studio(runConfig: object, attempts: Record<string, object>) {
  const posts: { path: string; body: unknown }[] = [];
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
    if (path === "/api/project/run-config") return Response.json(runConfig);
    if (request.method === "POST") {
      posts.push({ path, body: await request.json() });
      return Response.json(attempt(path.includes("run-again") ? "a2" : "a1"));
    }
    const read = path.match(/^\/api\/project\/attempts\/([^/]+)$/);
    if (read && attempts[read[1] ?? ""]) return Response.json(attempts[read[1] ?? ""]);
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), posts };
}

const approvable = {
  branch: "integration",
  version: "v1sha",
  complete: true,
  problems: [],
  render_count: 1,
  can_approve: true,
  attempt_id: null,
  attempts: [],
  can_run_again: false,
};

const failedRunConfig = {
  ...approvable,
  can_approve: false,
  attempt_id: "a1",
  attempts: [{ attempt_id: "a1", link: "/results/a1" }],
  can_run_again: true,
};

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

const DISCLOSURE = "This run makes one real render through comfy-opt and ComfyUI.";

test.each([
  ["Approve and go", approvable, {}],
  ["Run again", failedRunConfig, { a1: failedAttempt }],
])("%s asks first, saying the run makes one real render, and sends nothing until the operator confirms", async (name, runConfig, attempts) => {
  visit("/integration");
  const fake = studio(runConfig, attempts);
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name }));

  const dialog = await screen.findByRole("dialog", { name: "Start a real render?" });
  expect(within(dialog).getByText(DISCLOSURE)).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Start the render" })).toBeEnabled();
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeEnabled();
  expect(fake.posts).toEqual([]);
});

test.each([
  ["Cancel", async (user: ReturnType<typeof userEvent.setup>) => user.click(await screen.findByRole("button", { name: "Cancel" }))],
  ["Escape", async (user: ReturnType<typeof userEvent.setup>) => user.keyboard("{Escape}")],
])("%s on the approval confirmation starts nothing, leaves Approve and go available and returns focus to it", async (_, dismiss) => {
  visit("/integration");
  const fake = studio(approvable, {});
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Approve and go" }));
  await screen.findByRole("dialog", { name: "Start a real render?" });
  await dismiss(user);

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("button", { name: "Approve and go" })).toHaveFocus();
  expect(screen.queryByText(/Running/)).toBeNull();
  expect(fake.posts).toEqual([]);
});

test("cancelling the Run again confirmation starts nothing and returns focus to Run again", async () => {
  visit("/integration");
  const fake = studio(failedRunConfig, { a1: failedAttempt });
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Run again" }));
  await user.click(await screen.findByRole("button", { name: "Cancel" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("button", { name: "Run again" })).toHaveFocus();
  expect(fake.posts).toEqual([]);
});

test("confirming the approval sends the version with the confirmation, once", async () => {
  visit("/integration");
  const fake = studio(approvable, { a1: attempt("a1") });
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Approve and go" }));
  await user.dblClick(await screen.findByRole("button", { name: "Start the render" }));

  expect(await screen.findByText(/Running/)).toBeVisible();
  expect(fake.posts).toEqual([{ path: "/api/project/approvals", body: { version: "v1sha", confirmed_real_render: true } }]);
});

test("confirming Run again sends the confirmation for the attempt shown", async () => {
  visit("/integration");
  const fake = studio(failedRunConfig, { a1: failedAttempt, a2: attempt("a2") });
  render(<App api={fake.api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Run again" }));
  await user.click(await screen.findByRole("button", { name: "Start the render" }));

  await waitFor(() => expect(fake.posts).toHaveLength(1));
  expect(fake.posts).toEqual([{ path: "/api/project/attempts/a1/run-again", body: { confirmed_real_render: true } }]);
});

test("a result address and an attempt that exists offer no confirmation and send nothing", async () => {
  visit("/results/a1");
  const fake = studio(failedRunConfig, { a1: failedAttempt });
  render(<App api={fake.api} />);

  await screen.findByRole("region", { name: "Result" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button", { name: /Approve and go|Run again|Start the render/ })).toBeNull();
  expect(fake.posts).toEqual([]);
});
