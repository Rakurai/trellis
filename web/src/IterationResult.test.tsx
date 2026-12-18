import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";
import type { IterationSource } from "./iteration";
import { iterationRecord } from "./iterationFixtures";

/*
 * The iteration card at the existing result address, `/results/:attemptId`, which reopens after a restart. The studio's own
 * attempt answers as it does elsewhere (ResultLayout, PartialResult); the iteration comes from an injected `IterationSource`,
 * the one seam through which a producer's record reaches the card. Without a source the surface stays disconnected and shows
 * nothing extra; a supplied source that fails is reported. Nothing here fixes a response format. Copy fixed here: the card sits
 * inside the "Result" region, and a failed read shows "Iteration record unavailable" with its reason.
 */

const ATTEMPT = {
  attempt_id: "a1",
  state: "complete",
  failed: false,
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  can_fork: false,
  error_details: { state: "not_recorded" },
  explanation: null,
  result: { evaluation_version: "ev-1", evidence: { kind: "unrecorded" }, slots: [], checks: {} },
};

function boot(iterations: IterationSource) {
  window.history.replaceState(null, "", "/results/a1");
  const sent: string[] = [];
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    sent.push(`${request.method} ${path}`);
    if (path === "/api/studio")
      return Response.json({
        project: { name: "lighthouse", path: "/projects/lighthouse", read_only: false, main: { kind: "empty", revision_count: 0 } },
        location: "results/a1",
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/project/conversations/integration") return Response.json({ id: "integration", title: "Integration", messages: [] });
    if (path === "/api/project/attempts/a1") return Response.json(ATTEMPT);
    return new Response(null, { status: 404 });
  };
  const api = createApiClient({ baseUrl: "http://studio.test", fetch });
  const view = render(<App api={api} iterations={iterations} />);
  return { sent, view };
}

test("the selected result shows its iteration card beside the attempt's own result", async () => {
  const reads: string[] = [];
  boot({ read: async (attemptId) => (reads.push(attemptId), iterationRecord()) });

  const result = within(await screen.findByRole("region", { name: "Result" }));
  const card = within(await result.findByRole("region", { name: "Iteration" }));
  expect(card.getByLabelText("Identity")).toHaveTextContent("it-7f3a");
  expect(card.getByLabelText("Assessment")).toHaveTextContent("Not measured");
  expect(reads).toEqual(["a1"]);
});

test("reopening the address shows the same iteration and output identity without writing anything", async () => {
  const source: IterationSource = { read: async () => iterationRecord() };
  const first = boot(source);
  const before = within(await screen.findByRole("region", { name: "Iteration" }));
  const identity = before.getByLabelText("Identity").textContent;
  const output = before.getByLabelText("Output").textContent;
  first.view.unmount();

  const second = boot(source);
  const after = within(await screen.findByRole("region", { name: "Iteration" }));
  expect(after.getByLabelText("Identity").textContent).toBe(identity);
  expect(after.getByLabelText("Output").textContent).toBe(output);
  expect(after.getByLabelText("Output")).toHaveTextContent("sha256:dd44");
  // Viewing any result reports the studio's navigation location (`PUT /api/project/location`); that is not a change to workflow
  // history. Every other request must still be a read, so nothing renders, measures, publishes, approves or edits the project.
  const writes = [...first.sent, ...second.sent].filter((call) => !call.startsWith("GET ") && call !== "PUT /api/project/location");
  expect(writes).toEqual([]);
});

test("an unavailable iteration record is reported plainly and leaves the attempt's result visible", async () => {
  boot({
    read: async () => {
      throw new Error("The producer does not report iteration records.");
    },
  });

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(await result.findByText("Iteration record unavailable")).toBeVisible();
  expect(result.getByText("The producer does not report iteration records.")).toBeVisible();
  expect(result.queryByRole("region", { name: "Iteration" })).toBeNull();
  expect(result.getByText("Evaluation version ev-1")).toBeVisible();
});
