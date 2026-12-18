import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";
import { failedWarning, missedPolish, passed, refused, review, revision, unavailableImageWarning, unverifiedWarning } from "./mainFixtures";

/*
 * Slice #169, R1, R2, R7 and R10: the result view offers Accept baseline as Main only when the studio says the result is
 * acceptable, shows what accepting would publish first, and says in the studio's words when it cannot or did not. The
 * wire contract these tests fake is in tests/main_support.py and the studio's route tests prove it.
 *
 * Copy fixed here. The result view gains a region named "Acceptance" below the result. It shows the workflow's node types
 * under the heading "Workflow", "Evaluation version <v>", each check as "<label>, <kind>, <Output n | All outputs>:
 * <Passed | Failed | Unverified>", each missed optional target as "Missed optional target: <label>, <Output n | All
 * outputs>: <failed | missing evidence>", and, when the offer is acceptable, a button named "Accept baseline as Main". A
 * refusal shows each refusal's `message` in a list and no button. After accepting, the region shows a link named "Main
 * revision <n>" to /main/revisions/<n> in place of the button.
 */

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };

const attempt = {
  attempt_id: "a1",
  state: "complete",
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  progress: null,
  link: "/results/a1",
  conversation_position: { kind: "at_revision", revision: 4 },
  error_details: { state: "not_recorded" },
  result: {
    evaluation_version: "ev-1",
    evidence: { kind: "unrecorded" },
    slots: [
      {
        slot_id: "output-1",
        index: 1,
        status: "scored",
        scores: { aesthetic: 0.8125 },
        image: { kind: "available", url: "/api/project/attempts/a1/outputs/output-1/image" },
      },
    ],
    verdicts: [
      { check_id: "aesthetic-floor", label: "Aesthetic floor", kind: "required", scope: "per_output", slot_id: "output-1", verdict: "passed" },
    ],
    qualification: { qualifies: true, reasons: [] },
  },
};

function openResult(reviewBody: object, main: Parameters<typeof fakeStudio>[0] = {}) {
  window.history.replaceState(null, "", "/results/a1");
  const studio = fakeStudio({
    project: lighthouse,
    attempts: { a1: attempt },
    ...main,
    main: { reviews: { a1: reviewBody }, creates: revision(1, "a1"), ...main.main },
  });
  render(<App api={studio.api} events={studio.events.open} />);
  return studio;
}

async function acceptance() {
  return within(await screen.findByRole("region", { name: "Acceptance" }));
}

test("an acceptable result shows the workflow, evaluation version and evidence before the action, and nothing is sent until it is used", async () => {
  const studio = openResult(review("a1"));

  const region = await acceptance();

  expect(region.getByRole("heading", { name: "Workflow" })).toBeVisible();
  expect(region.getByText(/LoadImage/)).toBeVisible();
  expect(region.getByText(/SaveImage/)).toBeVisible();
  expect(region.getByText("Evaluation version ev-1")).toBeVisible();
  expect(region.getByText("Aesthetic floor, required, Output 1: Passed")).toBeVisible();
  expect(region.getByRole("button", { name: "Accept baseline as Main" })).toBeEnabled();
  expect(studio.main.accepted).toEqual([]);
});

test("using the action sends the displayed review's token for that result, then shows the revision's link and Main in the sidebar", async () => {
  const user = userEvent.setup();
  const studio = openResult(review("a1"));
  const region = await acceptance();

  await user.click(region.getByRole("button", { name: "Accept baseline as Main" }));

  expect(await region.findByRole("link", { name: "Main revision 1" })).toHaveAttribute("href", "/main/revisions/1");
  expect(studio.main.accepted).toEqual([{ attempt: "a1", token: "token-1" }]);
  expect(region.queryByRole("button", { name: "Accept baseline as Main" })).not.toBeInTheDocument();
  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });
  expect(await within(sidebar).findByRole("link", { name: "Main · revision 1" })).toHaveAttribute("href", "/main/revisions/1");
});

test.each([
  ["an attempt still running", refused({ kind: "running", message: "This result is still running, so it cannot be accepted yet." })],
  ["an interrupted attempt", refused({ kind: "interrupted", message: "The engine stopped before it reported an end, so this result cannot be accepted." })],
  ["a workflow that can no longer be read", refused({ kind: "workflow_unavailable", message: "The approved workflow of this result can no longer be read, so it cannot be applied to Main." })],
  ["a Main that already has a revision", refused({ kind: "main_has_revision", revision: 1, message: "Main already has revision 1, so this result cannot be accepted." })],
])("%s is refused in the studio's words and no action is offered", async (_name, offer) => {
  const studio = openResult(review("a1", { offer }));

  const region = await acceptance();

  for (const refusal of (offer as { refusals: { message: string }[] }).refusals)
    expect(region.getByText(refusal.message)).toBeVisible();
  expect(region.queryByRole("button", { name: "Accept baseline as Main" })).not.toBeInTheDocument();
  expect(studio.main.accepted).toEqual([]);
});

test("a workflow that can no longer be read shows the evidence without a Workflow section and offers no action", async () => {
  const base = review("a1");
  const message = "The approved workflow of this result can no longer be read, so it cannot be applied to Main.";
  openResult({ ...base, offer: refused({ kind: "workflow_unavailable", message }), evidence: { ...base.evidence, workflow: null } });

  const region = await acceptance();

  expect(region.getByText(message)).toBeVisible();
  expect(region.getByText("Aesthetic floor, required, Output 1: Passed")).toBeVisible();
  expect(region.queryByRole("heading", { name: "Workflow" })).not.toBeInTheDocument();
  expect(region.queryByRole("button", { name: "Accept baseline as Main" })).not.toBeInTheDocument();
});

test.each([
  ["a failed required check", failedWarning, "failed", "Aesthetic floor, required, Output 1: Failed"],
  ["an unverified required check", unverifiedWarning, "unverified", "Aesthetic floor, required, Output 1: Unverified"],
  ["an image that is no longer retained", unavailableImageWarning, "passed", "Aesthetic floor, required, Output 1: Passed"],
])("%s is shown by the studio's message beside the verdicts and the action is still offered", async (_name, warning, verdict, verdictLine) => {
  const base = review("a1");
  const evidence = { ...base.evidence, verdicts: [{ ...passed, verdict }], warnings: [warning] };
  const studio = openResult({ ...base, evidence });

  const region = await acceptance();

  const warnings = within(region.getByRole("region", { name: "Warnings" }));
  expect(warnings.getByText(warning.message)).toBeVisible();
  expect(region.getByText(verdictLine)).toBeVisible();
  expect(region.getByRole("button", { name: "Accept baseline as Main" })).toBeEnabled();
  expect(studio.main.accepted).toEqual([]);
});

test("a result with no warnings shows no Warnings region", async () => {
  openResult(review("a1"));

  const region = await acceptance();

  expect(await region.findByRole("button", { name: "Accept baseline as Main" })).toBeEnabled();
  expect(region.queryByRole("region", { name: "Warnings" })).not.toBeInTheDocument();
});

test("a result still running has no evidence to show, only the reason", async () => {
  openResult(review("a1", { evidence: null, offer: refused({ kind: "running", message: "Still running." }) }));

  const region = await acceptance();

  expect(region.getByText("Still running.")).toBeVisible();
  expect(region.queryByRole("heading", { name: "Workflow" })).not.toBeInTheDocument();
  expect(region.queryByRole("button")).not.toBeInTheDocument();
});

test("a missed optional target is shown on the acceptance and the action is still offered", async () => {
  const base = review("a1");
  openResult({ ...base, evidence: { ...base.evidence, missed_optional_targets: [missedPolish] } });

  const region = await acceptance();

  expect(region.getByText("Missed optional target: Polish, Output 1: failed")).toBeVisible();
  expect(region.getByRole("button", { name: "Accept baseline as Main" })).toBeEnabled();
});

test("a failed acceptance is explained in the studio's words, the review is read again and the same action can be retried", async () => {
  const message = "Main moved since you reviewed this result. Review it again.";
  const user = userEvent.setup();
  const studio = openResult(review("a1"), { main: { refuses: { status: 409, kind: "main_changed", message } } });
  const region = await acceptance();
  const reviews = studio.main.reviewed.length;

  await user.click(region.getByRole("button", { name: "Accept baseline as Main" }));

  expect(await region.findByRole("alert")).toHaveTextContent(message);
  await waitFor(() => expect(studio.main.reviewed.length).toBeGreaterThan(reviews));
  expect(region.getByRole("button", { name: "Accept baseline as Main" })).toBeEnabled();
  expect(screen.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();

  studio.main.clearRefusal();
  await user.click(region.getByRole("button", { name: "Accept baseline as Main" }));

  expect(await region.findByRole("link", { name: "Main revision 1" })).toBeVisible();
  expect(studio.main.accepted).toHaveLength(2);
});

test("opening the result and its output works without accepting, and the result's own content is unchanged", async () => {
  openResult(review("a1"));

  const result = await screen.findByRole("region", { name: "Result" });

  expect(within(result).getByText("All required checks passed")).toBeVisible();
  expect(within(result).getByRole("img", { name: "Output 1" })).toHaveAttribute(
    "src",
    "/api/project/attempts/a1/outputs/output-1/image",
  );
});
