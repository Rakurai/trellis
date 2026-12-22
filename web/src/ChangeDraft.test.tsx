import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { openCard, openCardView, renderStudio, workspaceRoutes } from "./testSupport";
import type { OpenCard } from "./queries";

// Optimus's row kinds (`clo schema row-kinds`) and the rows of its caller fixture rubric. They are the studio's answers
// here; the page holds no list of its own, so a page that did would not match what these say.
const rowKinds = {
  measurements: [],
  row_kinds: [
    { kind_id: "execution_duration", label: "Execution duration", answer_type: "float", source: "run", subject_scope: "execution", bounds: { min: 0 }, units: "seconds" },
    { kind_id: "warning_count", label: "Warnings logged", answer_type: "integer", source: "run", subject_scope: "execution", bounds: { min: 0 } },
    { kind_id: "subject_present", label: "Named subject is visible", answer_type: "boolean", source: "vlm", subject_scope: "output", parameters: [{ name: "subject", type: "text" }] },
    { kind_id: "dominant_style", label: "Dominant visual style", answer_type: "text", source: "vlm", subject_scope: "output", allowed_values: ["photographic", "illustrated", "diagrammatic"] },
  ],
};

const row = (question_id: string, kind_id: string, text: string, value: number | string | null = null) => ({ question_id, kind_id, text, value });

const rows = () => [
  row("q-duration", "execution_duration", "How long did the execution take?"),
  row("q-warning-count", "warning_count", "How many warnings were logged during execution?"),
  row("q-subject-present", "subject_present", "Is a lighthouse visible?"),
  row("q-dominant-style", "dominant_style", "What is the dominant visual style?"),
  row("q-cottage-visible", "subject_present", "Is a keeper's cottage visible?"),
];

const draft = (overrides: Record<string, unknown> = {}) =>
  ({ ...openCard({ change: "Make the sky red" }), context: "The reference shows a lighthouse", sample_count: 2, rows: rows(), replying: false, ...overrides }) as unknown as OpenCard;

function open(card: OpenCard) {
  const saved: Record<string, unknown>[] = [];
  const studio = renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/card": () => openCardView({ open: card }),
      "GET /api/project/row-kinds": () => rowKinds,
      "PUT /api/project/branches/main/card": async (request) => {
        const body = await request.json();
        saved.push(body);
        return { ...card, ...body };
      },
    }),
  );
  return { saved, studio };
}

const rowsOf = async () => within(await screen.findByRole("list", { name: "How to judge it" })).getAllByRole("listitem") as [HTMLElement, HTMLElement, HTMLElement, HTMLElement, HTMLElement];

test("the draft shows what to change, context and image count, rows from the schema with the controls their kinds give, and no goal", async () => {
  open(draft());

  expect(await screen.findByRole("textbox", { name: "What to change" })).toHaveValue("Make the sky red");
  expect(screen.getByRole("textbox", { name: "Context" })).toHaveValue("The reference shows a lighthouse");
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toHaveValue(2);
  expect(screen.queryByText(/goal/i)).toBeNull();
  const [duration, warnings, subject, style, cottage] = await rowsOf();
  expect(within(duration).getByRole("combobox", { name: "Row type" })).toHaveDisplayValue("Execution duration");
  expect(within(duration).getByRole("textbox", { name: "Question" })).toHaveValue("How long did the execution take?");
  expect(within(duration).getByRole("spinbutton", { name: "Value" })).toHaveAttribute("min", "0");
  expect(within(duration).getByText("seconds")).toBeVisible();
  expect(within(warnings).getByRole("spinbutton", { name: "Value" })).toHaveAttribute("min", "0");
  expect(within(subject).queryByRole("spinbutton", { name: "Value" })).toBeNull();
  expect(within(subject).queryByRole("combobox", { name: "Value" })).toBeNull();
  const allowed = within(style).getByRole("combobox", { name: "Value" });
  expect(within(allowed).getAllByRole("option").map((option) => option.textContent)).toEqual(expect.arrayContaining(["photographic", "illustrated", "diagrammatic"]));
  expect(within(cottage).getByRole("combobox", { name: "Row type" })).toHaveDisplayValue("Named subject is visible");
  const kinds = within(duration).getByRole("combobox", { name: "Row type" });
  expect(within(kinds).getAllByRole("option").map((option) => option.textContent)).toEqual(["Execution duration", "Warnings logged", "Named subject is visible", "Dominant visual style"]);
});

test("an edit is saved as the whole form as it reads, and removing and adding rows are saved too", async () => {
  const { saved } = open(draft());
  const instruction = await screen.findByRole("textbox", { name: "What to change" });

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");
  await userEvent.tab();
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0]).toMatchObject({ change: "Make the sky blue", context: "The reference shows a lighthouse", sample_count: 2 });
  expect((saved[0]?.rows as unknown[]).length).toBe(5);

  await userEvent.click(within((await rowsOf())[1]).getByRole("button", { name: "Remove row" }));
  await waitFor(() => expect(saved).toHaveLength(2));
  expect((saved[1]?.rows as { question_id: string }[]).map((r) => r.question_id)).toEqual(["q-duration", "q-subject-present", "q-dominant-style", "q-cottage-visible"]);

  await userEvent.click(screen.getByRole("button", { name: "Add row" }));
  await waitFor(() => expect(saved).toHaveLength(3));
  const added = (saved[2]?.rows as { question_id: string | null; kind_id: string }[]).at(-1);
  expect(added).toMatchObject({ question_id: null, kind_id: "execution_duration" });
});

test("while an agent reply runs every field and control of the draft is read-only", async () => {
  open(draft({ replying: true }));

  expect(await screen.findByRole("textbox", { name: "What to change" })).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "Context" })).toBeDisabled();
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Add row" })).toBeDisabled();
  const [first] = await rowsOf();
  expect(within(first).getByRole("combobox", { name: "Row type" })).toBeDisabled();
  expect(within(first).getByRole("textbox", { name: "Question" })).toBeDisabled();
  expect(within(first).getByRole("button", { name: "Remove row" })).toBeDisabled();
});

test("Submit cannot start a change draft yet and says that Approve & Go is not available", async () => {
  const { studio } = open(draft());

  expect(await screen.findByRole("button", { name: "Submit" })).toBeDisabled();
  expect(screen.getByText(/Approve & Go is not available yet/)).toBeVisible();
  expect(studio.calls).not.toContain("POST /api/project/branches/main/card/submit");
});
