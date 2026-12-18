import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Evidence kinds beyond placeholder (slice #239, S2.1, R4). The wire contract these tests fake, which Pydantic owns:
 * `evidence.kind` is also `measured`, `unjudged` (the images were kept but none was scored) or `unfamiliar` (scores are
 * shown, the scale is unknown). Studio judges nothing itself: the checks shown are the ones the engine recorded, and
 * unjudged evidence must read as different from a check the engine recorded as failed.
 */

const image = { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" };

const attempt = (evidence: object, slot: object, checks: object) => ({
  attempt_id: "a1",
  state: "complete",
  failed: false,
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  error_details: { state: "not_recorded" },
  explanation: null,
  result: {
    evaluation_version: "ev-1",
    slots: [{ slot_id: "output-1", index: 1, image, ...slot }],
    checks,
    evidence,
  },
});

function renderResult(body: object) {
  window.history.replaceState(null, "", "/results/a1");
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
    if (path === "/api/project/attempts/a1") return Response.json(body);
    return new Response(null, { status: 404 });
  };
  render(<App api={createApiClient({ baseUrl: "http://studio.test", fetch })} />);
}

test("a measured result shows the check the engine recorded as failed beside the served image", async () => {
  renderResult(
    attempt(
      { kind: "measured" },
      { status: "scored", scores: { aesthetic: 0.1 }, checks: [{ name: "required.hat", status: "failed", reason: "no hat" }] },
      { "required.hat": { status: "failed", passed: 0, failed: 1, unverified: 0 } },
    ),
  );

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(output.getByText("The engine recorded a failed check for this output.")).toBeVisible();
  expect(output.getByText("aesthetic: 0.1")).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Checks" })).getByText("required.hat: failed (0 passed, 1 failed, 0 unverified)")).toBeVisible();
  expect(screen.queryByText(/Unjudged|Unfamiliar|Placeholder/)).toBeNull();
});

test("an unjudged result keeps its image, says nothing was scored and shows no failed check", async () => {
  renderResult(
    attempt(
      { kind: "unjudged" },
      { status: "evaluation_failed_with_image" },
      { "required.hat": { status: "unverified", passed: 0, failed: 0, unverified: 1 } },
    ),
  );

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByRole("img", { name: "Output 1" })).toBeVisible();
  const checks = within(screen.getByRole("region", { name: "Checks" }));
  expect(checks.getByText(/^Unjudged evidence\. .* scored none of them/)).toBeVisible();
  expect(checks.getByText("required.hat: unverified (0 passed, 0 failed, 1 unverified)")).toBeVisible();
  expect(checks.queryByText(/: failed|: passed/)).toBeNull();
  expect(screen.queryByText("The engine recorded a failed check for this output.")).toBeNull();
  expect(screen.queryByText(/Placeholder/)).toBeNull();
});

test("an unfamiliar result shows its scores and image and the engine's checks as recorded", async () => {
  renderResult(
    attempt(
      { kind: "unfamiliar" },
      { status: "scored", scores: { aesthetic: 0.9 } },
      { "required.hat": { status: "unverified", passed: 0, failed: 0, unverified: 1 } },
    ),
  );

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(output.getByText("aesthetic: 0.9")).toBeVisible();
  const checks = within(screen.getByRole("region", { name: "Checks" }));
  expect(checks.getByText(/^Unfamiliar evaluator\. .* scale is unknown/)).toBeVisible();
  expect(checks.getByText("required.hat: unverified (0 passed, 0 failed, 1 unverified)")).toBeVisible();
  expect(screen.queryByText(/Placeholder|Unjudged/)).toBeNull();
});
