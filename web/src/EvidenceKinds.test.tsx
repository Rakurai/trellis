import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Evidence kinds beyond placeholder (slice #239, S2.1, R4). The wire contract these tests fake, which Pydantic owns:
 * `evidence.kind` is also `measured` (the checks were judged from the scores, so a low score is a failed check beside
 * the image), `unjudged` (the images were kept but none was scored; no check was judged) or `unfamiliar` (scores are
 * shown, the scale is unknown, no check was judged). Unjudged evidence must read as different from a failed check.
 */

const image = { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" };

const attempt = (evidence: object, slot: object, qualification: object, verdict: string) => ({
  attempt_id: "a1",
  state: "complete",
  failed: false,
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  progress: null,
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  error_details: { state: "not_recorded" },
  explanation: null,
  result: {
    evaluation_version: "ev-1",
    slots: [{ slot_id: "output-1", index: 1, image, ...slot }],
    verdicts: [
      { check_id: "floor", label: "Floor", kind: "required", scope: "per_output", slot_id: "output-1", verdict },
    ],
    evidence,
    qualification,
  },
});

const missing = [{ check_id: "floor", label: "Floor", slot_id: "output-1", cause: "missing_evidence" }];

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

test("a measured result with a low score shows a failed check beside the served image", async () => {
  renderResult(
    attempt(
      { kind: "measured" },
      { status: "scored", scores: { aesthetic: 0.1 } },
      { qualifies: false, reasons: [{ check_id: "floor", label: "Floor", slot_id: "output-1", cause: "failed" }] },
      "failed",
    ),
  );

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(output.getByText("Low score. A check failed for this output.")).toBeVisible();
  expect(output.getByText("aesthetic: 0.1")).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Checks" })).getByText("Floor, required, Output 1: Failed")).toBeVisible();
  expect(screen.getByRole("heading", { name: "Not every required check passed" })).toBeVisible();
  expect(screen.queryByText(/Unjudged|Unfamiliar|Placeholder/)).toBeNull();
});

test("an unjudged result keeps its image, says nothing was scored and shows no failed check", async () => {
  renderResult(attempt({ kind: "unjudged" }, { status: "evaluation_failed_with_image" }, { qualifies: false, reasons: missing }, "unverified"));

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByRole("img", { name: "Output 1" })).toBeVisible();
  const qualification = within(screen.getByRole("region", { name: "Qualification" }));
  expect(qualification.getByRole("heading", { name: "No verdict" })).toBeVisible();
  expect(qualification.getByText(/^Unjudged evidence\. .* scored none of them/)).toBeVisible();
  const checks = within(screen.getByRole("region", { name: "Checks" }));
  expect(checks.getByText("Floor, required, Output 1: Unverified")).toBeVisible();
  expect(checks.queryByText(/Failed|Passed/)).toBeNull();
  expect(screen.queryByText("Low score. A check failed for this output.")).toBeNull();
  expect(screen.queryByText(/Placeholder/)).toBeNull();
});

test("an unfamiliar result shows its scores and image and leaves every check unverified", async () => {
  renderResult(
    attempt({ kind: "unfamiliar" }, { status: "scored", scores: { aesthetic: 0.9 } }, { qualifies: false, reasons: missing }, "unverified"),
  );

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(output.getByText("aesthetic: 0.9")).toBeVisible();
  const qualification = within(screen.getByRole("region", { name: "Qualification" }));
  expect(qualification.getByRole("heading", { name: "No verdict" })).toBeVisible();
  expect(qualification.getByText(/^Unfamiliar evaluator\. .* scale is unknown/)).toBeVisible();
  expect(within(screen.getByRole("region", { name: "Checks" })).getByText("Floor, required, Output 1: Unverified")).toBeVisible();
  expect(screen.queryByText(/Placeholder|Unjudged/)).toBeNull();
});
