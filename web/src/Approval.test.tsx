import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * The wire contract these tests fake (slice #65). Pydantic owns it; the backend tasks publish it in openapi.json.
 *   GET  /api/project/run-config          -> { branch, version, complete, problems: [{kind, message}], render_count, can_approve, attempt_id | null }
 *   POST /api/project/approvals {version} -> attempt
 *   GET  /api/project/attempts/{id}       -> attempt
 *   attempt = { attempt_id, state: "running" | "complete", run_config_version, seeds, output_count,
 *               bindings: [{slot, reference, purpose}], progress: {completed, total} | null, link, result | null }
 *   result  = { evaluation_version, slots: [{ slot_id, index, status: "scored", scores: {axis: number}, image: {kind: "available", url} }],
 *               verdicts, qualification }   (slice #86 adds the last two; Qualification.test.tsx fixes their shape;
 *               slice #96 adds slot `status`, and PartialResult.test.tsx fixes the statuses other than "scored")
 */

interface Problem {
  kind: string;
  message: string;
}

interface RunConfigView {
  branch: string;
  version: string;
  complete: boolean;
  problems: Problem[];
  render_count: number;
  can_approve: boolean;
  attempt_id: string | null;
  /** Slice #130: every attempt of the version, oldest first, and whether the server offers Run again. */
  attempts: { attempt_id: string; link: string }[];
  can_run_again: boolean;
}

const runningAttempt = {
  attempt_id: "a1",
  state: "running",
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [{ slot: "style_ref", reference: "ref-lighthouse", purpose: "structure" }],
  progress: { completed: 0, total: 1 },
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  result: null,
};

const completeAttempt = {
  ...runningAttempt,
  state: "complete",
  progress: null,
  result: {
    evaluation_version: "ev-1",
    slots: [
      {
        slot_id: "output-1",
        index: 1,
        status: "scored",
        scores: { aesthetic: 0.8125, adherence: 0.5 },
        image: { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" },
      },
    ],
    verdicts: [
      {
        check_id: "aesthetic-floor",
        label: "Aesthetic floor",
        kind: "required",
        scope: "per_output",
        slot_id: "output-1",
        verdict: "passed",
      },
    ],
    qualification: { qualifies: true, reasons: [] },
  },
};

const approvable: RunConfigView = {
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

/** Fakes the network boundary: the shell routes plus the baseline routes. Attempt reads step through `attempts`. */
function baselineStudio(runConfig: RunConfigView, attempts: object[] = [runningAttempt]) {
  const approvals: unknown[] = [];
  let reads = 0;
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project: { name: "lighthouse", path: "/projects/lighthouse", main: { kind: "empty", revision_count: 0 } },
        location: "integration",
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/project/location") return Response.json({ location: "integration" });
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", messages: [] });
    if (path === "/api/project/run-config") return Response.json(runConfig);
    if (path === "/api/project/approvals" && request.method === "POST") {
      approvals.push(await request.json());
      return Response.json(attempts[0]);
    }
    if (path === "/api/project/attempts/a1") return Response.json(attempts[Math.min(reads++, attempts.length - 1)]);
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), approvals };
}

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

const main = () => screen.getByRole("main");

test("a complete run config offers Approve and go with the number of renders and no cost estimate", async () => {
  visit("/integration");
  render(<App api={baselineStudio(approvable).api} />);

  expect(await within(await screen.findByRole("main")).findByRole("button", { name: "Approve and go" })).toBeEnabled();
  expect(within(main()).getByText(/\b1 render\b/)).toBeVisible();
  expect(within(main()).queryByText(/[$€£]|minute|second|hour/i)).toBeNull();
});

test("approving shows the running attempt with its progress and a link to its result", async () => {
  visit("/integration");
  const studio = baselineStudio(approvable);
  render(<App api={studio.api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Approve and go" }));

  expect(await within(main()).findByText(/Running/)).toBeVisible();
  expect(within(main()).getByText("0 of 1 outputs")).toBeVisible();
  expect(within(main()).getByRole("link", { name: "Open result" })).toHaveAttribute("href", "/results/a1");
  expect(studio.approvals).toEqual([{ version: "v1sha" }]);
});

test("a second click on Approve and go never approves a different version", async () => {
  visit("/integration");
  const studio = baselineStudio(approvable);
  render(<App api={studio.api} />);
  const user = userEvent.setup();

  await user.dblClick(await screen.findByRole("button", { name: "Approve and go" }));
  await within(main()).findByText(/Running/);

  expect(studio.approvals.length).toBeGreaterThan(0);
  expect(new Set(studio.approvals.map((body) => JSON.stringify(body)))).toEqual(new Set(['{"version":"v1sha"}']));
});

test("an incomplete run config names each missing piece and cannot be approved", async () => {
  visit("/integration");
  const problems: [Problem, Problem] = [
    { kind: "image_slot_unbound", message: "The input slot pose_ref has no reference bound to it." },
    { kind: "seeds_missing", message: "No seeds are declared." },
  ];
  const studio = baselineStudio({ ...approvable, complete: false, can_approve: false, problems });
  render(<App api={studio.api} />);

  expect(await within(await screen.findByRole("main")).findByText(problems[0].message)).toBeVisible();
  expect(within(main()).getByText(problems[1].message)).toBeVisible();
  expect(within(main()).queryByRole("button", { name: "Approve and go" })).toBeNull();
  expect(studio.approvals).toEqual([]);
});

test("an approval declaring more outputs than the engine supports is refused with the reason before it is sent", async () => {
  visit("/integration");
  const reason = "The approval declares 2 outputs and this engine supports 1.";
  const studio = baselineStudio({
    ...approvable,
    render_count: 2,
    can_approve: false,
    problems: [{ kind: "output_capacity_exceeded", message: reason }],
  });
  render(<App api={studio.api} />);

  expect(await within(await screen.findByRole("main")).findByText(reason)).toBeVisible();
  expect(within(main()).queryByRole("button", { name: "Approve and go" })).toBeNull();
  expect(studio.approvals).toEqual([]);
});

test("a version that already has an attempt links to it and offers no second approval", async () => {
  visit("/integration");
  render(<App api={baselineStudio({ ...approvable, attempt_id: "a1", attempts: [{ attempt_id: "a1", link: "/results/a1" }] }).api} />);

  expect(await within(await screen.findByRole("main")).findByRole("link", { name: "Open result" })).toHaveAttribute(
    "href",
    "/results/a1",
  );
  expect(within(main()).queryByRole("button", { name: "Approve and go" })).toBeNull();
});

test("the result address shows one slot per output with its retained image, scores and evaluation version", async () => {
  visit("/results/a1");
  render(<App api={baselineStudio(approvable, [completeAttempt]).api} />);

  const slot = await screen.findByRole("img", { name: "Output 1" });
  expect(slot).toHaveAttribute("src", "/api/project/attempts/a1/outputs/output-1/image");
  expect(within(main()).getByText("aesthetic: 0.8125")).toBeVisible();
  expect(within(main()).getByText("adherence: 0.5")).toBeVisible();
  expect(within(main()).getByText(/ev-1/)).toBeVisible();
  expect(within(main()).queryByText(/Running/)).toBeNull();
});

test("a running attempt keeps refreshing and stops saying running once the server reports it complete", async () => {
  visit("/results/a1");
  render(<App api={baselineStudio(approvable, [runningAttempt, runningAttempt, completeAttempt]).api} />);

  expect(await within(await screen.findByRole("main")).findByText(/Running/)).toBeVisible();
  expect(within(main()).getByText("0 of 1 outputs")).toBeVisible();

  expect(await screen.findByRole("img", { name: "Output 1" }, { timeout: 5000 })).toBeVisible();
  expect(within(main()).queryByText(/Running/)).toBeNull();
  expect(within(main()).queryByText("0 of 1 outputs")).toBeNull();
}, 10000);

/*
 * Slice #120. A project with no proposal version yet has no run config: GET /api/project/run-config answers 404 with
 * the declared `run_config_missing` failure. That is an absence, not a failure, so the Integration location shows no
 * run config card and no error alert for it (the Proposal section already says there is no proposal yet). Any other
 * failure to load the run config is still shown in the studio's own words.
 */
function studioWhereRunConfigFails(status: number, kind: string, message: string) {
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project: { name: "lighthouse", path: "/projects/lighthouse", main: { kind: "empty", revision_count: 0 } },
        location: "integration",
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/project/location") return Response.json({ location: "integration" });
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", messages: [] });
    if (path === "/api/project/proposal/versions") return Response.json({ versions: [] });
    if (path === "/api/project/references") return Response.json({ references: [] });
    if (path === "/api/project/run-config") return Response.json({ error: { kind, message } }, { status });
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

test("a project with no proposal version yet shows no run config card and no error for it", async () => {
  visit("/integration");
  render(<App api={studioWhereRunConfigFails(404, "run_config_missing", "The proposal has no version yet.")} />);

  expect(await screen.findByText(/No proposal yet/)).toBeVisible();
  expect(screen.queryByRole("region", { name: "Run config" })).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByText(/did not load/i)).toBeNull();
});

test("a run config that cannot be read is still reported in the studio's own words", async () => {
  visit("/integration");
  const message = "The newest version is not a readable run config.";
  render(<App api={studioWhereRunConfigFails(422, "run_config_invalid", message)} />);

  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByRole("region", { name: "Run config" })).toBeNull();
});
