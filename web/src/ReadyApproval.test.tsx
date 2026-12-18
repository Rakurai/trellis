import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { sampleWorkflow } from "./fakeProposal";
import { fakeStudio } from "./fakeStudio";

/*
 * Approval follows the displayed Ready proposal (issue #308, rev 1). The baseline-execution story's rules are unchanged:
 * the operator approves the exact version shown, only approval or a confirmed Run again starts a render, and the server
 * owns whether either is allowed, the render count and the problems.
 *
 * The studio is faked at its network boundary with synthetic versions. GET /api/project/run-config answers for the
 * newest stored version only, its attempts and its `can_approve` / `can_run_again`; 404 `run_config_missing` while no
 * version exists. POST /api/project/approvals for a version that is not the newest answers 409 `version_not_current`.
 * The card gets no action for a version other than the one the proposal region displays, and a confirmation dialog
 * opened for one version or attempt closes without sending when the server's answer moves to another.
 */

const v1 = "1".repeat(40);
const v2 = "2".repeat(40);
const ready = { kind: "ready" } as const;

interface Attempt {
  attempt_id: string;
  version: string;
  state: "running" | "interrupted";
}

type Routes = NonNullable<NonNullable<Parameters<typeof fakeStudio>[0]>["routes"]>;

const refusal = (status: number, kind: string, message: string) => Response.json({ error: { kind, message } }, { status });

/** The baseline routes of the studio. Every approval and Run again request it receives is recorded. */
function baseline(seeded: Attempt[]) {
  const attempts = seeded;
  const approvals: unknown[] = [];
  const reruns: string[] = [];
  const view = (attempt: Attempt) => ({
    attempt_id: attempt.attempt_id,
    state: attempt.state,
    failed: false,
    run_config_version: attempt.version,
    seeds: [1],
    output_count: 1,
    bindings: [],
    link: `/results/${attempt.attempt_id}`,
    conversation_position: { kind: "unknown" },
    error_details: { state: "not_recorded" },
    result: null,
  });
  const start = (version: string): Attempt => {
    const attempt: Attempt = { attempt_id: `a${attempts.length + 1}`, version, state: "running" };
    attempts.push(attempt);
    return attempt;
  };
  const routes: Routes = (path, request, latest) => {
    const newest = latest();
    const own = newest ? attempts.filter((attempt) => attempt.version === newest.id) : [];
    const last = own.at(-1);
    if (path === "/api/project/run-config") {
      if (!newest) return refusal(404, "run_config_missing", "The proposal has no version yet.");
      return Response.json({
        branch: "integration",
        version: newest.id,
        complete: newest.ready,
        problems: [],
        render_count: 1,
        can_approve: newest.ready && own.length === 0,
        attempt_id: last?.attempt_id ?? null,
        attempts: own.map((attempt) => ({ attempt_id: attempt.attempt_id, link: `/results/${attempt.attempt_id}` })),
        can_run_again: last?.state === "interrupted",
      });
    }
    if (path === "/api/project/approvals" && request.method === "POST")
      return (async () => {
        const body = (await request.json()) as { version: string };
        approvals.push(body);
        if (body.version !== newest?.id) return refusal(409, "version_not_current", "That version is no longer the newest.");
        return Response.json(view(own[0] ?? start(body.version)));
      })();
    const rerun = path.match(/^\/api\/project\/attempts\/([^/]+)\/run-again$/);
    if (rerun && request.method === "POST") {
      reruns.push(rerun[1] ?? "");
      if (!last || last.attempt_id !== rerun[1] || last.state !== "interrupted") return refusal(409, "attempt_not_failed", "That attempt cannot run again.");
      return Response.json(view(start(last.version)));
    }
    const read = path.match(/^\/api\/project\/attempts\/([^/]+)$/);
    const found = attempts.find((attempt) => attempt.attempt_id === read?.[1]);
    if (read) return found ? Response.json(view(found)) : refusal(404, "attempt_not_found", "That result is not recorded.");
    return null;
  };
  return { routes, approvals, reruns };
}

async function open(versions: { readiness: typeof ready }[], attempts: Attempt[] = []) {
  window.history.replaceState(null, "", "/integration");
  const server = baseline(attempts);
  const studio = fakeStudio({
    project: { name: "lighthouse", path: "/projects/lighthouse" },
    proposal: versions,
    saveReadiness: ready,
    routes: server.routes,
  });
  render(<App api={studio.api} events={studio.events.open} />);
  return { studio, server, user: userEvent.setup() };
}

const approveButton = async () => within(await screen.findByRole("region", { name: "Run config" })).findByRole("button", { name: "Approve and go" });
const cardNow = () => within(screen.getByRole("region", { name: "Run config" }));
const proposal = () => within(screen.getByRole("region", { name: "Proposal" }));
const dialog = () => screen.queryByRole("dialog", { name: "Start a real render?" });

async function confirm(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Start the render" }));
}

test("saving a Ready proposal into a workspace that loaded without a run config offers Approve and go without a reload, and starts nothing", async () => {
  const { server, user } = await open([]);
  expect(await screen.findByText(/No proposal yet/)).toBeVisible();
  expect(screen.queryByRole("region", { name: "Run config" })).toBeNull();

  await user.upload(proposal().getByLabelText("Workflow file"), new File([sampleWorkflow], "workflow.json", { type: "application/json" }));
  await user.click(proposal().getByRole("button", { name: "Save version" }));

  expect(await approveButton()).toBeEnabled();
  expect(cardNow().getByText(/\b1 render\b/)).toBeVisible();
  expect(proposal().getByRole("heading", { name: "Version 1111111" })).toBeVisible();
  expect(server.approvals).toEqual([]);
  expect(server.reruns).toEqual([]);
});

test.each([
  ["a proposal event", "announced"],
  ["a stream reconnect after a missed event", "quiet"],
] as const)("%s refreshes the card, keeps the older displayed version, and offers approval only for the version displayed", async (_, delivery) => {
  const { studio, server, user } = await open([{ readiness: ready }]);
  expect(await approveButton()).toBeEnabled();

  if (delivery === "announced") studio.agent.draft({ readiness: ready });
  else {
    studio.events.drop();
    studio.agent.draft({ readiness: ready }, { announce: false });
    studio.events.reconnect(1);
  }

  await waitFor(() => expect(cardNow().queryByRole("button", { name: "Approve and go" })).toBeNull());
  expect(proposal().getByRole("heading", { name: "Version 1111111" })).toBeVisible();
  expect(server.approvals).toEqual([]);

  await user.click(proposal().getByRole("button", { name: "Version 2222222 Ready" }));
  await user.click(await approveButton());
  await confirm(user);

  await waitFor(() => expect(server.approvals).toEqual([{ version: v2, confirmed_real_render: true }]));
});

test("a confirmation opened for one version closes without sending when a newer version arrives", async () => {
  const { studio, server, user } = await open([{ readiness: ready }]);
  await user.click(await approveButton());
  expect(dialog()).toBeVisible();

  studio.agent.draft({ readiness: ready });

  await waitFor(() => expect(dialog()).toBeNull());
  expect(server.approvals).toEqual([]);
  expect(cardNow().queryByRole("button", { name: "Approve and go" })).toBeNull();
});

test("a Run again confirmation opened for one attempt closes without sending when a newer version arrives, and no retry is offered for the older attempt", async () => {
  const { studio, server, user } = await open([{ readiness: ready }], [{ attempt_id: "a1", version: v1, state: "interrupted" }]);
  await user.click(await within(await screen.findByRole("region", { name: "Run config" })).findByRole("button", { name: "Run again" }));
  expect(dialog()).toBeVisible();

  studio.agent.draft({ readiness: ready });

  await waitFor(() => expect(dialog()).toBeNull());
  expect(server.reruns).toEqual([]);
  expect(server.approvals).toEqual([]);
  expect(cardNow().queryByRole("button", { name: "Run again" })).toBeNull();
});

test("saving a later version after an approved attempt shows its own approval, not the earlier attempt, and approving it asks for the later version", async () => {
  const { server, user } = await open([{ readiness: ready }]);
  await user.click(await approveButton());
  await confirm(user);
  expect(await within(await screen.findByRole("region", { name: "Run config" })).findByText(/Running/)).toBeVisible();
  expect(server.approvals).toEqual([{ version: v1, confirmed_real_render: true }]);

  const seeds = proposal().getByRole("textbox", { name: "Seeds" });
  await user.clear(seeds);
  await user.type(seeds, "7");
  await user.click(proposal().getByRole("button", { name: "Save version" }));

  expect(await approveButton()).toBeEnabled();
  expect(proposal().getByRole("heading", { name: "Version 2222222" })).toBeVisible();
  expect(cardNow().queryByText(/Running/)).toBeNull();
  expect(cardNow().queryByRole("link", { name: /Open result/ })).toBeNull();
  expect(cardNow().queryByRole("button", { name: "Run again" })).toBeNull();
  expect(server.approvals).toHaveLength(1);

  await user.click(await approveButton());
  await confirm(user);

  expect(await cardNow().findByRole("link", { name: "Open result" })).toHaveAttribute("href", "/results/a2");
  expect(server.approvals).toEqual([
    { version: v1, confirmed_real_render: true },
    { version: v2, confirmed_real_render: true },
  ]);
  expect(server.reruns).toEqual([]);
});

test("a Run again confirmation opened for one attempt closes without sending when another attempt of the same version becomes the latest", async () => {
  const attempts: Attempt[] = [{ attempt_id: "a1", version: v1, state: "interrupted" }];
  const { studio, server, user } = await open([{ readiness: ready }], attempts);
  await user.click(await within(await screen.findByRole("region", { name: "Run config" })).findByRole("button", { name: "Run again" }));
  expect(dialog()).toBeVisible();

  attempts.push({ attempt_id: "a2", version: v1, state: "interrupted" });
  studio.events.drop();
  studio.events.reconnect(1);

  await waitFor(() => expect(dialog()).toBeNull());
  expect(server.reruns).toEqual([]);
  expect(server.approvals).toEqual([]);

  await user.click(await cardNow().findByRole("button", { name: "Run again" }));
  await confirm(user);
  await waitFor(() => expect(server.reruns).toEqual(["a2"]));
});

test("a Run again confirmation for an attempt started here closes without sending when another attempt of the same version becomes the latest, and only that attempt can then run again", async () => {
  const attempts: Attempt[] = [];
  const { studio, server, user } = await open([{ readiness: ready }], attempts);
  await user.click(await approveButton());
  await confirm(user);
  expect(await cardNow().findByText(/Running/)).toBeVisible();
  expect(attempts.map((each) => each.attempt_id)).toEqual(["a1"]);

  attempts[0]!.state = "interrupted";
  studio.events.drop();
  studio.events.reconnect(1);
  await user.click(await cardNow().findByRole("button", { name: "Run again" }));
  expect(dialog()).toBeVisible();

  attempts.push({ attempt_id: "a2", version: v1, state: "interrupted" });
  studio.events.drop();
  studio.events.reconnect(1);

  await waitFor(() => expect(dialog()).toBeNull());
  expect(server.reruns).toEqual([]);

  await user.click(await cardNow().findByRole("button", { name: "Run again" }));
  await confirm(user);
  await waitFor(() => expect(server.reruns).toEqual(["a2"]));
  expect(server.approvals).toEqual([{ version: v1, confirmed_real_render: true }]);
});
