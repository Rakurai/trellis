import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * What the engine recorded of an attempt, beside its verdicts (slice #276, task #281, R2b). The wire contract these tests fake,
 * which Pydantic owns: a slot may carry `checks` [{ name, status, reason }], `recorded_detections` { element: present | absent |
 * not_judged }, `metrics` { name: number }, `missing_evidence` [{ kind, target }] and `unreadable_evidence` [field]; the result may
 * carry `checks` { name: { status, passed, failed, unverified } } and `unreadable_evidence`. Every part is absent where the
 * engine recorded none. The copy fixed here: one control named "Recorded details" opens the failure fields, the nested prose and
 * each output's evidence as plain text, and an attempt with nothing recorded offers no control.
 */

const ATTEMPT = "/api/project/attempts/a1";
const MARKUP = "<b>detail</b> & more";

const slot = (changes: object = {}) => ({
  slot_id: "output-1",
  index: 1,
  status: "evaluation_failed_with_image",
  image: { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" },
  ...changes,
});

const attempt = (slots: object[], changes: object = {}) => ({
  attempt_id: "a1",
  state: "complete",
  failed: false,
  run_config_version: "v1sha",
  seeds: [1],
  output_count: slots.length,
  bindings: [],
  progress: null,
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  error_details: { state: "not_recorded" },
  explanation: null,
  result: {
    evaluation_version: "ev-1",
    slots,
    verdicts: [{ check_id: "floor", label: "Floor", kind: "required", scope: "per_output", slot_id: "output-1", verdict: "unverified" }],
    evidence: { kind: "unjudged" },
    qualification: { qualifies: false, reasons: [{ check_id: "floor", label: "Floor", slot_id: "output-1", cause: "missing_evidence" }] },
  },
  ...changes,
});

async function openResult(body: object) {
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
    if (path === "/api/project/conversations/integration") return Response.json({ id: "integration", title: "Integration", messages: [] });
    if (path === ATTEMPT) return Response.json(body);
    return new Response(null, { status: 404 });
  };
  const view = render(<App api={createApiClient({ baseUrl: "http://studio.test", fetch })} />);
  const result = within(await screen.findByRole("region", { name: "Result" }));
  return { result, user: userEvent.setup(), view };
}

test("an output's recorded detections, metrics and missing evidence open as plain text beside unchanged verdicts", async () => {
  const body = attempt([
    slot({
      recorded_detections: { glasses: "not_judged", hat: "absent", [MARKUP]: "present" },
      metrics: { sharpness: 0.25 },
      missing_evidence: [{ kind: "analyst_not_configured", target: "glasses" }],
    }),
  ]);
  const { result, user, view } = await openResult(body);
  const details = await result.findByRole("button", { name: "Recorded details" });
  expect(details).toHaveAttribute("aria-expanded", "false");
  expect(result.queryByText("Detection hat: absent")).toBeNull();

  await user.click(details);

  const output = within(result.getByRole("region", { name: "Recorded evidence · Output 1" }));
  expect(output.getByText("Detection glasses: not_judged")).toBeVisible();
  expect(output.getByText("Detection hat: absent")).toBeVisible();
  expect(output.getByText(`Detection ${MARKUP}: present`)).toBeVisible();
  expect(output.getByText("Metric sharpness: 0.25")).toBeVisible();
  expect(output.getByText("Missing evidence analyst_not_configured: glasses")).toBeVisible();
  expect(result.getByText("Floor, required, Output 1: Unverified")).toBeVisible();
  expect(result.getByText("Floor, Output 1: missing evidence")).toBeVisible();
  expect(view.container.querySelector("b")).toBeNull();
});

test("recorded output checks show their own status and reason apart from the verdicts, with the run's counts", async () => {
  const body = attempt(
    [
      slot({
        checks: [
          { name: "engine-sharp", status: "failed", reason: null },
          { name: "engine-tone", status: "unverified", reason: "analyst_not_configured" },
        ],
      }),
    ],
    {},
  );
  (body.result as Record<string, unknown>).checks = {
    "engine-sharp": { status: "failed", passed: 0, failed: 1, unverified: 0 },
    "engine-tone": { status: "unverified", passed: 0, failed: 0, unverified: 1 },
  };
  const { result, user } = await openResult(body);

  await user.click(await result.findByRole("button", { name: "Recorded details" }));

  const output = within(result.getByRole("region", { name: "Recorded evidence · Output 1" }));
  expect(output.getByText("Check engine-sharp: failed")).toBeVisible();
  expect(output.getByText("Check engine-tone: unverified (analyst_not_configured)")).toBeVisible();
  const counts = within(result.getByRole("list", { name: "Recorded checks" }));
  expect(counts.getByText("Check engine-sharp: failed (0 passed, 1 failed, 0 unverified)")).toBeVisible();
  expect(counts.getByText("Check engine-tone: unverified (0 passed, 0 failed, 1 unverified)")).toBeVisible();
  expect(result.getByText("Floor, required, Output 1: Unverified")).toBeVisible();
});

test("evidence the adapter could not read is named for its output and for the run, and the image stays", async () => {
  const body = attempt([slot({ unreadable_evidence: ["detections"], metrics: { a: 1 } })]);
  (body.result as Record<string, unknown>).unreadable_evidence = ["checks"];
  const { result, user } = await openResult(body);

  await user.click(await result.findByRole("button", { name: "Recorded details" }));

  const output = within(result.getByRole("region", { name: "Recorded evidence · Output 1" }));
  expect(output.getByText("The record's detections could not be read.")).toBeVisible();
  expect(output.getByText("Metric a: 1")).toBeVisible();
  expect(result.getByText("The record's checks could not be read.")).toBeVisible();
  expect(result.getByRole("img", { name: "Output 1" })).toBeVisible();
});

test("a failure with no output opens its fields and nested prose as literal text", async () => {
  const prose = { failure: `render stopped on ${MARKUP}`, nodes: { "9": { errors: ["first", { detail: "second" }], count: 2 } } };
  const body = attempt([], {
    failed: true,
    explanation: { code: "render_failed", text: "The render failed." },
    error_details: { state: "recorded", phase: "runtime", code: "node_error", message: MARKUP, node_id: "9", prose },
    result: null,
  });
  const { result, user, view } = await openResult(body);

  await user.click(await result.findByRole("button", { name: "Recorded details" }));

  const failure = within(result.getByRole("region", { name: "Recorded failure" }));
  expect(failure.getByText("runtime")).toBeVisible();
  expect(failure.getByText("node_error")).toBeVisible();
  expect(failure.getByText(MARKUP)).toBeVisible();
  expect(failure.getByText("9", { selector: "li > span:last-child" })).toBeVisible();
  expect(failure.getByText(`render stopped on ${MARKUP}`)).toBeVisible();
  expect(failure.getByText("first")).toBeVisible();
  expect(failure.getByText("second")).toBeVisible();
  expect(failure.getByText("2")).toBeVisible();
  expect(view.container.querySelector("b")).toBeNull();
});

test("an attempt that recorded no details, checks or detections offers no control", async () => {
  const { result } = await openResult(attempt([slot({ image: { kind: "unavailable" } })]));

  expect(await result.findByText("Floor, required, Output 1: Unverified")).toBeVisible();
  expect(result.queryByRole("button", { name: "Recorded details" })).toBeNull();
});
