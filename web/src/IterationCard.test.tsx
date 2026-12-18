import { render, screen, within } from "@testing-library/react";
import { IterationCard } from "./IterationCard";
import { iterationRecord } from "./iterationFixtures";

/*
 * The common iteration card, rendered from the agreed semantics (docs/design/studio-spec.md, "Read an iteration") with no
 * server, so each test names one fact the card must keep apart from its neighbours. Copy fixed here: a region named
 * "Iteration"; the exact identity under "Identity"; "Starting from" naming the actual parent; "Requested" and "Applied" lists
 * of changes; "Inputs" and "Settings" lists; "Execution" status; "Output"; and "Assessment". The card is read-only and never
 * offers an action that renders, measures, publishes or approves.
 */

function open(changes: Parameters<typeof iterationRecord>[0] = {}) {
  render(<IterationCard record={iterationRecord(changes)} />);
  return within(screen.getByRole("region", { name: "Iteration" }));
}

test("the iteration is named by its identity and actual parent, never by its title", () => {
  const card = open();
  expect(card.getByLabelText("Identity")).toHaveTextContent("it-7f3a");
  expect(card.getByText("Rain on glass")).toBeVisible();
  expect(card.getByLabelText("Starting from")).toHaveTextContent("it-2c91");
  expect(card.getByLabelText("Starting from")).toHaveTextContent("wf-41d0");

  // A second iteration that shares the display title stays distinguishable.
  const other = within(render(<IterationCard record={iterationRecord({ id: "it-9b02" })} />).container);
  expect(other.getByLabelText("Identity")).toHaveTextContent("it-9b02");
  expect(other.getByLabelText("Identity")).not.toHaveTextContent("it-7f3a");
});

test("a first iteration states its empty origin instead of a parent", () => {
  const card = open({ parent: { kind: "empty_origin" } });
  expect(card.getByLabelText("Starting from")).toHaveTextContent("Empty origin");
  expect(card.queryByText(/it-2c91/)).toBeNull();
});

test("the requested change is kept apart from the change that was applied", () => {
  const card = open();
  const requested = within(card.getByRole("list", { name: "Requested" }));
  const applied = within(card.getByRole("list", { name: "Applied" }));
  expect(requested.getByText("Grain 0.2 to 0.4")).toBeVisible();
  expect(requested.getByText("Add a vignette")).toBeVisible();
  expect(applied.getByText("Grain 0.2 to 0.4")).toBeVisible();
  expect(applied.queryByText("Add a vignette")).toBeNull();
});

test("a request that changed nothing says so rather than showing an empty list", () => {
  const card = open({ changes: { requested: [{ label: "Add a vignette" }], applied: [] } });
  expect(card.getByText("Nothing was applied.")).toBeVisible();
  expect(card.getByText("Add a vignette")).toBeVisible();
});

test("each input shows its role and exact identity, so equal filenames stay distinct", () => {
  const card = open();
  const inputs = within(card.getByRole("list", { name: "Inputs" }));
  const expected: [string, string][] = [
    ["composition", "sha256:aa11"],
    ["palette", "sha256:bb22"],
    ["texture", "sha256:cc33"],
  ];
  for (const [role, identity] of expected) {
    const item = within(inputs.getByRole("listitem", { name: role }));
    expect(item.getByText(identity)).toBeVisible();
    expect(item.getByText("ref.png")).toBeVisible();
  }
});

test("settings show what was requested beside what took effect, including a resolved seed", () => {
  const card = open();
  const settings = within(card.getByRole("list", { name: "Settings" }));
  expect(settings.getByRole("listitem", { name: "grain" })).toHaveTextContent("0.4");
  expect(settings.getByRole("listitem", { name: "seed" })).toHaveTextContent("Requested 0, effective 1234");
});

test("a successful execution with no assessment is plainly unmeasured and never a failure", () => {
  const card = open();
  expect(card.getByLabelText("Execution")).toHaveTextContent("Succeeded");
  expect(card.getByLabelText("Assessment")).toHaveTextContent("Not measured");
  expect(card.queryByText(/fail/i)).toBeNull();
  expect(card.queryByRole("img", { name: /score/i })).toBeNull();
  expect(card.getByRole("img", { name: "Output of it-7f3a" })).toHaveAttribute("src", "/api/project/iterations/it-7f3a/output");
  expect(card.getByText("sha256:dd44")).toBeVisible();
});

test("a failed execution keeps its summary, its inputs and its request with no image", () => {
  const card = open({ execution: { status: "failed", summary: "The render engine rejected the workflow." }, output: { state: "none" } });
  expect(card.getByLabelText("Execution")).toHaveTextContent("Failed");
  expect(card.getByText("The render engine rejected the workflow.")).toBeVisible();
  expect(card.getByLabelText("Output")).toHaveTextContent("No output was retained");
  expect(card.queryByRole("img")).toBeNull();
  expect(card.getByRole("list", { name: "Inputs" })).toBeVisible();
  expect(card.getByLabelText("Assessment")).toHaveTextContent("Not measured");
});

test("an unavailable artifact keeps its slot and identity and leaves every other fact visible", () => {
  const card = open({ output: { state: "unavailable", identity: "sha256:dd44" } });
  expect(card.getByLabelText("Output")).toHaveTextContent("Image unavailable");
  expect(card.getByLabelText("Output")).toHaveTextContent("sha256:dd44");
  expect(card.queryByRole("img")).toBeNull();
  expect(card.getByLabelText("Execution")).toHaveTextContent("Succeeded");
  expect(card.getByLabelText("Assessment")).toHaveTextContent("Not measured");
  expect(card.getByRole("list", { name: "Inputs" })).toBeVisible();
});

test("the card offers no action that renders, measures, publishes or approves", () => {
  const card = open();
  expect(card.queryAllByRole("button")).toEqual([]);
  expect(card.queryByRole("link", { name: /run|measure|accept|approve|publish/i })).toBeNull();
});

test("observations list each measurement apart: a zero, an unjudged image and a failed assessment read differently, and none claims the image is unmeasured", () => {
  const card = open({
    assessment: {
      kind: "observed",
      observations: [
        { name: "Silhouette match", outcome: { kind: "scored", value: 0 } },
        { name: "Palette distance", outcome: { kind: "unjudged" } },
        { name: "Fine detail", outcome: { kind: "failed", reason: "The measurement could not be completed." } },
      ],
    },
  });
  const items = within(card.getByRole("region", { name: "Assessment" })).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([
    "Silhouette match: 0",
    "Palette distance: Unjudged. The evaluator kept the image but scored nothing.",
    "Fine detail: Evaluation failed. The measurement could not be completed.",
  ]);
  expect(card.queryByText("Not measured")).toBeNull();
});

test("a measurement the presentation supplies appears with the assessment, and an unmeasured card keeps saying so", () => {
  render(<IterationCard record={iterationRecord()} measure={<button type="button">Measure something</button>} />);
  const assessment = within(within(screen.getByRole("region", { name: "Iteration" })).getByRole("region", { name: "Assessment" }));
  expect(assessment.getByText("Not measured")).toBeVisible();
  expect(assessment.getByRole("button", { name: "Measure something" })).toBeVisible();
});
