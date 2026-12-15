import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * An interrupted attempt shown in words with no action on it (slice #109, R8). The wire contract these tests fake, which
 * Pydantic owns: an attempt's `state` is "running", "complete" or "interrupted". An interrupted attempt has `progress`
 * null and a `result` of the same shape as a complete one: the outputs the engine finished keep their slots, and every
 * other slot has status "missing" (docs and tests of slice #96 fix the slot statuses).
 *
 * The copy is fixed here. The result address shows, for an interrupted attempt:
 *   "Interrupted. The render engine stopped before it reported a result."
 *   "Outputs it finished are kept and every other output is shown as missing. Trellis did not start it again."
 * and never "Running", never "The run ended without producing any usable output." (that sentence is a finished run
 * with no output, which is a different thing), and no button. The run config card on Integration shows "Interrupted"
 * and the link "Open result", and one button, "Run again" (slice #130 supersedes slice #109's no-button rule here; the
 * result address still has no button). There is no Approve and go.
 *
 * Slice #120, R7: an interrupted attempt qualifies from the evidence it finished, so its verdict can be "Qualifies".
 * The Qualification section then says, beside that verdict, "This run was interrupted. The verdict uses only the
 * outputs it finished." for either verdict, and never for an attempt that is not interrupted.
 */

const ATTEMPT = "/api/project/attempts/a1";

const interrupted = (slots: object[], verdicts: object[] = [], reasons: object[] = []) => ({
  attempt_id: "a1",
  state: "interrupted",
  run_config_version: "v1sha",
  seeds: slots.map((_, i) => i + 1),
  output_count: slots.length,
  bindings: [],
  progress: null,
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  result: { evaluation_version: "ev-1", slots, verdicts, qualification: { qualifies: false, reasons } },
});

const finished = {
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125 },
  image: { kind: "available", url: `${ATTEMPT}/outputs/output-1/image` },
};
const missing = (n: number) => ({ slot_id: `output-${n}`, index: n, status: "missing" });

function studio(attempt: object, runConfig?: object) {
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
    if (path === "/api/project/run-config" && runConfig) return Response.json(runConfig);
    if (path === ATTEMPT) return Response.json(attempt);
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

const runConfig = {
  branch: "integration",
  version: "v1sha",
  complete: true,
  problems: [],
  render_count: 2,
  can_approve: false,
  attempt_id: "a1",
  attempts: [{ attempt_id: "a1", link: "/results/a1" }],
  can_run_again: true,
};

test("the result of an interrupted attempt says so in words, keeps what finished and offers no action", async () => {
  window.history.replaceState(null, "", "/results/a1");
  const reason = {
    check_id: "floor",
    label: "Floor",
    slot_id: "output-2",
    cause: "missing_evidence",
  };
  render(
    <App
      api={studio(
        interrupted(
          [finished, missing(2)],
          [
            { check_id: "floor", label: "Floor", kind: "required", scope: "per_output", slot_id: "output-1", verdict: "passed" },
            { check_id: "floor", label: "Floor", kind: "required", scope: "per_output", slot_id: "output-2", verdict: "unverified" },
          ],
          [reason],
        ),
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
  expect(result.getByText("Does not qualify")).toBeVisible();
  expect(result.getByText(/Floor, Output 2: missing evidence/)).toBeVisible();
  expect(result.queryByText(/Running/)).toBeNull();
  expect(within(screen.getByRole("figure", { name: "Output 1" })).getByRole("img", { name: "Output 1" })).toHaveAttribute(
    "src",
    `${ATTEMPT}/outputs/output-1/image`,
  );
  expect(
    within(screen.getByRole("figure", { name: "Output 2" })).getByText("Missing. The engine produced no output for this slot."),
  ).toBeVisible();
  expect(screen.queryAllByRole("button")).toEqual([]);
});

test("an interrupted attempt with nothing finished is not described as a run that ended without output", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio(interrupted([missing(1), missing(2)]))} />);

  expect(await screen.findByText("Interrupted. The render engine stopped before it reported a result.")).toBeVisible();
  expect(screen.queryByText("The run ended without producing any usable output.")).toBeNull();
  expect(screen.getAllByRole("figure")).toHaveLength(2);
});

test("the run config card shows an interrupted attempt in words with a link to it and Run again beside it", async () => {
  window.history.replaceState(null, "", "/integration");
  render(<App api={studio(interrupted([finished, missing(2)]), runConfig)} />);

  const card = within(await screen.findByRole("region", { name: "Run config" }));
  expect(await card.findByText("Interrupted")).toBeVisible();
  expect(card.getByRole("link", { name: "Open result" })).toHaveAttribute("href", "/results/a1");
  expect(card.queryByText(/Running/)).toBeNull();
  expect(card.getAllByRole("button").map((button) => button.textContent)).toEqual(["Run again"]);
  expect(card.queryByRole("button", { name: "Approve and go" })).toBeNull();
});

const passed = (slot: string) => ({
  check_id: "floor",
  label: "Floor",
  kind: "required",
  scope: "per_output",
  slot_id: slot,
  verdict: "passed",
});

test("an interrupted attempt whose finished outputs satisfy every check shows Qualifies beside its interrupted status", async () => {
  window.history.replaceState(null, "", "/results/a1");
  const attempt = interrupted([finished], [passed("output-1")]);
  render(
    <App
      api={studio({ ...attempt, result: { ...attempt.result, qualification: { qualifies: true, reasons: [] } } })}
    />,
  );

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByText("Qualifies")).toBeVisible();
  expect(qualification.getByText("This run was interrupted. The verdict uses only the outputs it finished.")).toBeVisible();
  expect(screen.queryAllByRole("button")).toEqual([]);
});

test("an interrupted attempt that does not qualify says the same beside its verdict", async () => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio(interrupted([finished, missing(2)]))} />);

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByText("Does not qualify")).toBeVisible();
  expect(qualification.getByText("This run was interrupted. The verdict uses only the outputs it finished.")).toBeVisible();
});

test("a complete attempt's qualification does not mention an interruption", async () => {
  window.history.replaceState(null, "", "/results/a1");
  const attempt = interrupted([finished], [passed("output-1")]);
  render(
    <App
      api={studio({
        ...attempt,
        state: "complete",
        result: { ...attempt.result, qualification: { qualifies: true, reasons: [] } },
      })}
    />,
  );

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByText("Qualifies")).toBeVisible();
  expect(qualification.queryByText(/interrupted/i)).toBeNull();
});
