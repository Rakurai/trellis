import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * An interrupted attempt shown in words with no action on it (slice #109, R8). The wire contract these tests fake, which
 * Pydantic owns: an attempt's `state` is "running", "complete" or "interrupted". An interrupted attempt has a `result` of the same shape as a complete one: the outputs the engine finished keep their slots, and every
 * other slot has status "missing" (docs and tests of slice #96 fix the slot statuses).
 *
 * The copy is fixed here. The result address shows, for an interrupted attempt:
 *   "Interrupted. The render engine stopped before it reported a result."
 *   "Outputs it finished are kept and every other output is shown as missing. Trellis did not start it again."
 * and never "Running", never "The run ended without producing any usable output." (that sentence is a finished run
 * with no output, which is a different thing), and no button. *
 * Studio judges nothing for an interrupted attempt: the checks shown are whatever the engine recorded.
 */

const ATTEMPT = "/api/project/attempts/a1";

const interrupted = (slots: object[], checks: object = {}) => ({
  attempt_id: "a1",
  state: "interrupted",
  run_config_version: "v1sha",
  seeds: slots.map((_, i) => i + 1),
  output_count: slots.length,
  bindings: [],
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  error_details: { state: "not_recorded" },
  result: { evaluation_version: "ev-1", slots, checks, evidence: { kind: "unrecorded" } },
});

const finished = {
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125 },
  image: { kind: "available", url: `${ATTEMPT}/outputs/output-1/image` },
};
const missing = (n: number) => ({ slot_id: `output-${n}`, index: n, status: "missing" });

function studio(attempt: object) {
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
    if (path === ATTEMPT) return Response.json(attempt);
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

test("the result of an interrupted attempt says so in words, keeps what finished and offers no action", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(
    <App
      api={studio(
        interrupted([finished, missing(2)], { "required.hat": { status: "unverified", passed: 1, failed: 0, unverified: 1 } }),
      )}
    />,
  );

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(result.getByText("Interrupted. The render engine stopped before it reported a result.")).toBeVisible();
  expect(
    result.getByText(
      "Outputs it finished are kept and every other output is shown as missing. Trellis did not start it again.",
    ),
  ).toBeVisible();
  expect(result.getByText("required.hat: unverified (1 passed, 0 failed, 1 unverified)")).toBeVisible();
  expect(result.queryByText(/Running/)).toBeNull();
  expect(within(screen.getByRole("figure", { name: "Output 1" })).getByRole("img", { name: "Output 1" })).toHaveAttribute(
    "src",
    `${ATTEMPT}/outputs/output-1/image`,
  );
  expect(
    within(screen.getByRole("figure", { name: "Output 2" })).getByText("Missing. The engine produced no output for this slot."),
  ).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Result" })).queryAllByRole("button")).toEqual([]);
});
