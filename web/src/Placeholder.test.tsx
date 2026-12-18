import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Placeholder evidence on the result (live baseline slice 2, R4 and R5). The wire contract these tests fake, which
 * Pydantic owns: a result's `evidence` is `{ kind: "placeholder" }` when the engine's scorer is the placeholder and
 * `{ kind: "unrecorded" }` otherwise. The engine's checks are shown as recorded; the interface only says the scores are
 * not a judgment.
 *
 * The copy is fixed here. A placeholder result's Checks region shows the sentence "Placeholder evidence. These scores
 * come from a placeholder scorer, so they are not a judgment of the image."; each scored output carries the label
 * "Placeholder evidence" beside its scores, which stay visible. A result that is not placeholder evidence has no such wording.
 */

const STATEMENT =
  "Placeholder evidence. These scores come from a placeholder scorer, so they are not a judgment of the image.";

const scored = {
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125, adherence: 0.5 },
  image: { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" },
};

const attempt = (evidence: object, checks: object) => ({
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
    slots: [scored],
    checks,
    evidence,
  },
});

const unverified = { "required.hat": { status: "unverified", passed: 0, failed: 0, unverified: 1 } };
const placeholder = attempt({ kind: "placeholder" }, unverified);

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

test("a placeholder result says its scores are not a judgment of the image", async () => {
  renderResult(placeholder);

  const checks = within(await screen.findByRole("region", { name: "Checks" }));
  expect(checks.getByText(STATEMENT)).toBeVisible();
});

test("a placeholder result keeps its scores visible and labeled and shows the engine's checks as recorded", async () => {
  renderResult(placeholder);

  const output = within(await screen.findByRole("figure", { name: "Output 1" }));
  expect(output.getByText("Placeholder evidence")).toBeVisible();
  expect(output.getByText("aesthetic: 0.8125")).toBeVisible();
  expect(output.getByText("adherence: 0.5")).toBeVisible();
  const checks = within(screen.getByRole("region", { name: "Checks" }));
  expect(checks.getByText("required.hat: unverified (0 passed, 0 failed, 1 unverified)")).toBeVisible();
});

test("a result whose evidence is not placeholder has no placeholder wording", async () => {
  renderResult(attempt({ kind: "unrecorded" }, {}));

  await screen.findByRole("region", { name: "Checks" });
  expect(screen.queryByText(/placeholder/i)).toBeNull();
});
