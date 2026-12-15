import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * The result view's verdicts (slice #86, R7). The wire contract these tests fake, which Pydantic owns:
 *   result.verdicts       = [{ check_id, label, kind: "required" | "optional", scope: "per_output" | "aggregate",
 *                              slot_id: "output-<n>" | null, verdict: "passed" | "failed" | "unverified" }]
 *   result.qualification  = { qualifies, reasons: [{ check_id, label, slot_id | null, cause: "failed" | "missing_evidence" }] }
 * The copy is fixed here: a check reads "<label>, <kind>, <Output n | All outputs>: <Passed | Failed | Unverified>" and a
 * reason reads "<label>, <Output n | All outputs>: <failed | missing evidence>". Every state is in words, never color alone.
 */

type Verdict = "passed" | "failed" | "unverified";

interface CheckVerdict {
  check_id: string;
  label: string;
  kind: "required" | "optional";
  scope: "per_output" | "aggregate";
  slot_id: string | null;
  verdict: Verdict;
}

const slot = (n: number) => ({
  slot_id: `output-${n}`,
  index: n,
  status: "scored",
  scores: { aesthetic: 0.5 },
  image: { kind: "available", url: `/api/project/attempts/a1/outputs/output-${n}/image` },
});

const verdict = (
  label: string,
  kind: "required" | "optional",
  slot_id: string | null,
  outcome: Verdict,
): CheckVerdict => ({
  check_id: label.toLowerCase().replaceAll(" ", "-"),
  label,
  kind,
  scope: slot_id === null ? "aggregate" : "per_output",
  slot_id,
  verdict: outcome,
});

function attempt(
  verdicts: CheckVerdict[],
  qualification: { qualifies: boolean; reasons: object[] },
  state: "running" | "complete" = "complete",
) {
  return {
    attempt_id: "a1",
    state,
    run_config_version: "v1sha",
    seeds: [1, 2],
    output_count: 2,
    bindings: [],
    progress: state === "running" ? { completed: 0, total: 2 } : null,
    link: "/results/a1",
    conversation_position: { kind: "unknown" },
    result:
      state === "running" ? null : { evaluation_version: "ev-1", slots: [slot(1), slot(2)], verdicts, qualification },
  };
}

function renderResult(body: object) {
  window.history.replaceState(null, "", "/results/a1");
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
    if (path === "/api/project/attempts/a1") return Response.json(body);
    return new Response(null, { status: 404 });
  };
  render(<App api={createApiClient({ baseUrl: "http://studio.test", fetch })} />);
}

const checkTexts = async () => {
  const list = within(await screen.findByRole("region", { name: "Checks" })).getByRole("list");
  return within(list)
    .getAllByRole("listitem")
    .map((item) => item.textContent);
};

test("each check shows its verdict in words for its slot or for the aggregate, and a passing aggregate does not hide a failing output", async () => {
  renderResult(
    attempt(
      [
        verdict("Aesthetic floor", "required", "output-1", "passed"),
        verdict("Aesthetic floor", "required", "output-2", "failed"),
        verdict("Median aesthetic", "required", null, "passed"),
        verdict("Sharpness", "required", "output-1", "unverified"),
      ],
      { qualifies: false, reasons: [] },
    ),
  );

  expect(await checkTexts()).toEqual([
    "Aesthetic floor, required, Output 1: Passed",
    "Aesthetic floor, required, Output 2: Failed",
    "Median aesthetic, required, All outputs: Passed",
    "Sharpness, required, Output 1: Unverified",
  ]);
});

test("a result that does not qualify says so and names each check, slot and whether it failed or lacked evidence", async () => {
  renderResult(
    attempt(
      [
        verdict("Aesthetic floor", "required", "output-2", "failed"),
        verdict("Sharpness", "required", null, "unverified"),
      ],
      {
        qualifies: false,
        reasons: [
          { check_id: "aesthetic-floor", label: "Aesthetic floor", slot_id: "output-2", cause: "failed" },
          { check_id: "sharpness", label: "Sharpness", slot_id: null, cause: "missing_evidence" },
        ],
      },
    ),
  );

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByText("Does not qualify")).toBeVisible();
  expect(qualification.queryByText("Qualifies")).toBeNull();
  const reasons = qualification.getAllByRole("listitem").map((item) => item.textContent);
  expect(reasons).toEqual(["Aesthetic floor, Output 2: failed", "Sharpness, All outputs: missing evidence"]);
});

test("a result that qualifies says so, and a missed optional target stays visible with its outcome", async () => {
  renderResult(
    attempt(
      [verdict("Aesthetic floor", "required", "output-1", "passed"), verdict("Stretch goal", "optional", "output-1", "failed")],
      { qualifies: true, reasons: [] },
    ),
  );

  const qualification = within(await screen.findByRole("region", { name: "Qualification" }));
  expect(qualification.getByText("Qualifies")).toBeVisible();
  expect(qualification.queryByText("Does not qualify")).toBeNull();
  expect(qualification.queryAllByRole("listitem")).toEqual([]);
  expect(await checkTexts()).toContain("Stretch goal, optional, Output 1: Failed");
});

test("the evaluation version stays with the verdicts", async () => {
  renderResult(attempt([verdict("Aesthetic floor", "required", "output-1", "passed")], { qualifies: true, reasons: [] }));

  expect(within(await screen.findByRole("region", { name: "Qualification" })).getByText(/ev-1/)).toBeVisible();
});

test("an attempt still running shows no verdict and no qualification", async () => {
  renderResult(attempt([], { qualifies: false, reasons: [] }, "running"));

  expect(await screen.findByText(/Running/)).toBeVisible();
  expect(screen.queryByRole("region", { name: "Qualification" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Checks" })).toBeNull();
});
