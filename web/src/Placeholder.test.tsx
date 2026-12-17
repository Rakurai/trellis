import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Placeholder evidence on the result (live baseline slice 2, R4 and R5). The wire contract these tests fake, which
 * Pydantic owns: a result's `evidence` is `{ kind: "placeholder" }` when the engine's scorer is the placeholder and
 * `{ kind: "unrecorded" }` otherwise. The server has already made every check of a placeholder result unverified, so
 * the interface only has to say so.
 *
 * The copy is fixed here. A placeholder result's Qualification region shows the heading "No verdict" in place of
 * "All required checks passed" or "Not every required check passed" and the sentence "Placeholder evidence. These scores come from a placeholder
 * scorer, so the checks were not a judgment of the image."; each scored output carries the label "Placeholder
 * evidence" beside its scores, which stay visible. A result that is not placeholder evidence reads as it does today.
 */

const STATEMENT =
  "Placeholder evidence. These scores come from a placeholder scorer, so the checks were not a judgment of the image.";

const scored = {
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125, adherence: 0.5 },
  image: { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" },
};

const attempt = (evidence: object, qualification: object, verdict: string) => ({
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
    slots: [scored],
    verdicts: [
      { check_id: "floor", label: "Floor", kind: "required", scope: "per_output", slot_id: "output-1", verdict },
    ],
    evidence,
    qualification,
  },
});

const placeholder = attempt(
  { kind: "placeholder" },
  { qualifies: false, reasons: [{ check_id: "floor", label: "Floor", slot_id: "output-1", cause: "missing_evidence" }] },
  "unverified",
);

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

test("a placeholder result reaches no verdict and says its scores are not a judgment of the image", async () => {
  renderResult(placeholder);

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByRole("heading", { name: "No verdict" })).toBeVisible();
  expect(qualification.getByText(STATEMENT)).toBeVisible();
  expect(qualification.queryByText("All required checks passed")).toBeNull();
  expect(qualification.queryByText("Not every required check passed")).toBeNull();
});

test("a placeholder result keeps its scores visible and labeled and shows every check as unverified", async () => {
  renderResult(placeholder);

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByText("Placeholder evidence")).toBeVisible();
  expect(output.getByText("aesthetic: 0.8125")).toBeVisible();
  expect(output.getByText("adherence: 0.5")).toBeVisible();
  const checks = within(screen.getByRole("region", { name: "Checks" }));
  expect(checks.getByText("Floor, required, Output 1: Unverified")).toBeVisible();
  expect(checks.queryByText(/Passed|Failed/)).toBeNull();
});

test("a result whose evidence is not placeholder reads as it does today, with no placeholder wording", async () => {
  renderResult(attempt({ kind: "unrecorded" }, { qualifies: true, reasons: [] }, "passed"));

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByText("All required checks passed")).toBeVisible();
  expect(screen.queryByText(/placeholder/i)).toBeNull();
  expect(screen.queryByText("No verdict")).toBeNull();
});
