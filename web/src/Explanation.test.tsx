import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * A failed or unrecognized run explains itself in words (live baseline slice 1, R4 and R5). The wire contract these
 * tests fake, which Pydantic owns: an attempt view has `explanation`, null or `{ code, text }`. `code` is one of a
 * closed set the server owns and `text` is the fixed plain-words sentence the server chose; the page shows `text` as
 * given in the Result region, for a failed (complete, no scored slot) attempt and for an interrupted one, and shows
 * nothing extra when `explanation` is null.
 */

const ATTEMPT = "/api/project/attempts/a1";

const attempt = (state: "complete" | "interrupted", explanation: object | null) => ({
  attempt_id: "a1",
  state,
  run_config_version: "v1sha",
  seeds: [1],
  output_count: 1,
  bindings: [],
  progress: null,
  link: "/results/a1",
  failed: state === "complete",
  conversation_position: { kind: "unknown" },
  error_details: { state: "not_recorded" },
  explanation,
  result: {
    evaluation_version: "ev-1",
    slots: [{ slot_id: "output-1", index: 1, status: "missing" }],
    verdicts: [],
    evidence: { kind: "unrecorded" }, qualification: { qualifies: false, reasons: [] },
  },
});

function studio(body: object) {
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
    if (path === ATTEMPT) return Response.json(body);
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

const UNREACHABLE = {
  code: "comfyui_unreachable",
  text: "ComfyUI could not be reached, so nothing was rendered. Start ComfyUI and run again.",
};
const UNRECOGNIZED = {
  code: "result_unrecognized",
  text: "The engine reported a result Trellis does not recognize, so none of it was used. You can run again.",
};

test("a failed attempt shows the fixed explanation the server chose", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio(attempt("complete", UNREACHABLE))} />);

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(result.getByText(UNREACHABLE.text)).toBeVisible();
  expect(result.getByText("The run ended without producing any usable output.")).toBeVisible();
});

test("an interrupted attempt with an unrecognized result says so in words beside its interrupted status", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio(attempt("interrupted", UNRECOGNIZED))} />);

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(result.getByText("Interrupted. The render engine stopped before it reported a result.")).toBeVisible();
  expect(result.getByText(UNRECOGNIZED.text)).toBeVisible();
  expect(result.queryAllByRole("button")).toEqual([]);
});

test("an attempt with no explanation shows none", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio(attempt("complete", null))} />);

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(await result.findByText("The run ended without producing any usable output.")).toBeVisible();
  expect(result.queryByText(UNREACHABLE.text)).toBeNull();
});

const RECORDED = {
  state: "recorded",
  phase: "runtime",
  code: "node_error",
  message: "CUDA out of memory loading private-model.safetensors",
  node_id: "12",
  prose: { failure: "Sampler ran out of memory on node 12" },
};

test("the details the engine recorded of a failure open from the explanation as compact details", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio({ ...attempt("complete", UNREACHABLE), error_details: RECORDED })} />);
  const user = userEvent.setup();

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(result.getByText(UNREACHABLE.text)).toBeVisible();
  const details = result.getByRole("button", { name: /recorded details/i });
  expect(details).toHaveAttribute("aria-expanded", "false");
  expect(result.queryByText(RECORDED.message)).toBeNull();

  await user.click(details);

  expect(details).toHaveAttribute("aria-expanded", "true");
  expect(result.getByText(RECORDED.message)).toBeVisible();
  expect(result.getByText(RECORDED.prose.failure)).toBeVisible();
  expect(result.getByText("12")).toBeVisible();
});

test("an attempt that recorded no details offers none", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio({ ...attempt("complete", UNREACHABLE), error_details: { state: "not_recorded" } })} />);

  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(await result.findByText(UNREACHABLE.text)).toBeVisible();
  expect(result.queryByRole("button", { name: /recorded details/i })).toBeNull();
});
