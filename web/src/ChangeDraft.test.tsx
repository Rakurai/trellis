import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FakeStream, openCard, openCardView, optimusRefusal, renderStudio, workspaceRoutes } from "./testSupport";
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

const row = (question_id: string, kind_id: string, text: string, every_image = false) => ({ question_id, kind_id, text, value: null, every_image });

// The rubric fixture's summary "s-lighthouse-fraction" makes the lighthouse row "must be true for every image".
const rows = () => [
  row("q-duration", "execution_duration", "How long did the execution take?"),
  row("q-warning-count", "warning_count", "How many warnings were logged during execution?"),
  row("q-subject-present", "subject_present", "Is a lighthouse visible?", true),
  row("q-dominant-style", "dominant_style", "What is the dominant visual style?"),
  row("q-cottage-visible", "subject_present", "Is a keeper's cottage visible?"),
];

type Validation = { valid: boolean; errors: Record<string, unknown>[]; sample_count: number; removed: { question_id: string; text: string; summaries: string[] }[] };
const verdict = (overrides: Partial<Validation> = {}): Validation => ({ valid: true, errors: [], sample_count: 2, removed: [], ...overrides });
const error = (path: string, field: string | null, correction: string, question_id: string | null = null) => ({ path, code: "FIELD_VALUE", correction, field, question_id });

const draft = (overrides: Record<string, unknown> = {}) =>
  ({ ...openCard({ change: "Make the sky red" }), context: "The reference shows a lighthouse", sample_count: 2, rows: rows(), replying: false, ...overrides }) as unknown as OpenCard;

/** The studio with `card` open. `current` is what GET returns and changes with each save; `validation` answers the draft's validation. */
function open(card: OpenCard, options: { validation?: (saved: Record<string, unknown>[]) => Response | Validation; stream?: FakeStream } = {}) {
  const saved: Record<string, unknown>[] = [];
  let current = card;
  const studio = renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/card": () => openCardView({ open: current }),
      "GET /api/project/row-kinds": () => rowKinds,
      "PUT /api/project/branches/main/card": async (request) => {
        const body = await request.json();
        saved.push(body);
        current = { ...current, ...body };
        return current;
      },
      "POST /api/project/branches/main/card/validate": () => (options.validation ?? ((all) => verdict({ sample_count: (all.at(-1)?.sample_count as number | undefined) ?? 2 })))(saved),
    }),
    { stream: options.stream },
  );
  return { saved, studio, show: (next: OpenCard) => void (current = next) };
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

test("the effective image count Optimus reports is shown before submit, and an override is saved and followed by Optimus's new count", async () => {
  const { saved } = open(draft({ sample_count: null }));

  expect(await screen.findByText(/Optimus will use 2 images/)).toBeVisible();
  const count = screen.getByRole("spinbutton", { name: "Image count" });
  expect(count).toHaveValue(null);
  await userEvent.type(count, "4");
  await userEvent.tab();

  await waitFor(() => expect(saved.at(-1)).toMatchObject({ sample_count: 4 }));
  expect(await screen.findByText(/Optimus will use 4 images/)).toBeVisible();
});

test("an error Optimus names for a field is shown on that field with its correction, a row's on its row, and one with no field on the form", async () => {
  open(draft(), {
    validation: () =>
      verdict({
        valid: false,
        errors: [
          error("instruction", "change", "Say what to change in a sentence or two."),
          error("context", "context", "Context is text."),
          error("sample_count", "sample_count", "Use a whole number of at least 1."),
          error("rubric_edits[0].definition.text", "row", "Ask about one property.", "q-warning-count"),
          error("execution_controls.steps", null, "Steps run from 1 to 100."),
        ],
      }),
  });

  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  await waitFor(() => expect(instruction).toHaveAccessibleDescription(/Say what to change in a sentence or two\./));
  expect(instruction).toBeInvalid();
  expect(screen.getByRole("textbox", { name: "Context" })).toHaveAccessibleDescription(/Context is text\./);
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toHaveAccessibleDescription(/Use a whole number of at least 1\./);
  const [duration, warnings] = await rowsOf();
  expect(within(warnings).getByRole("textbox", { name: "Question" })).toHaveAccessibleDescription(/Ask about one property\./);
  expect(within(warnings).getByRole("textbox", { name: "Question" })).toBeInvalid();
  expect(within(duration).getByRole("textbox", { name: "Question" })).toBeValid();
  expect(screen.getByRole("alert", { name: "Validation" })).toHaveTextContent("Steps run from 1 to 100.");
  expect(instruction).toBeEnabled();
});

test("a validation Optimus cannot give is said in its words and leaves the form editable", async () => {
  const { saved } = open(draft(), { validation: () => optimusRefusal("clo validate is unavailable.", { code: "INFRASTRUCTURE_UNAVAILABLE", category: "halt" }, 502) });

  expect(await screen.findByRole("alert", { name: "Validation" })).toHaveTextContent("clo validate is unavailable.");
  const instruction = screen.getByRole("textbox", { name: "What to change" });
  expect(instruction).toBeEnabled();
  await userEvent.type(instruction, "!");
  await userEvent.tab();
  await waitFor(() => expect(saved).toHaveLength(1));
});

test("a boolean row carries 'must be true for every image', other rows do not, and the choice is saved with the row", async () => {
  const { saved } = open(draft());
  const [duration, , lighthouse, style, cottage] = await rowsOf();

  expect(within(lighthouse).getByRole("checkbox", { name: "Must be true for every image" })).toBeChecked();
  expect(within(cottage).getByRole("checkbox", { name: "Must be true for every image" })).not.toBeChecked();
  expect(within(duration).queryByRole("checkbox", { name: "Must be true for every image" })).toBeNull();
  expect(within(style).queryByRole("checkbox", { name: "Must be true for every image" })).toBeNull();

  await userEvent.click(within(cottage).getByRole("checkbox", { name: "Must be true for every image" }));

  await waitFor(() => expect(saved).toHaveLength(1));
  const flags = (saved[0]?.rows as { question_id: string; every_image: boolean }[]).map((each) => [each.question_id, each.every_image]);
  expect(flags).toEqual([["q-duration", false], ["q-warning-count", false], ["q-subject-present", true], ["q-dominant-style", false], ["q-cottage-visible", true]]);
});

test("while a reply runs the every-image choice is read-only", async () => {
  open(draft({ replying: true }));

  const [, , lighthouse] = await rowsOf();
  expect(within(lighthouse).getByRole("checkbox", { name: "Must be true for every image" })).toBeDisabled();
});

test("removing a row says, before submit, that its summary and any objective that names it go too", async () => {
  open(draft(), {
    validation: (saved) =>
      saved.length === 0
        ? verdict()
        : verdict({
            removed: [
              { question_id: "q-subject-present", text: "Is a lighthouse visible?", summaries: ["s-lighthouse-fraction"] },
              { question_id: "q-cottage-visible", text: "Is a keeper's cottage visible?", summaries: [] },
            ],
          }),
  });
  const rows = await rowsOf();
  expect(screen.queryByRole("status", { name: "Removed rows" })).toBeNull();

  await userEvent.click(within(rows[2]).getByRole("button", { name: "Remove row" }));

  const warning = await screen.findByRole("status", { name: "Removed rows" });
  expect(warning).toHaveTextContent("Is a lighthouse visible?");
  expect(warning).toHaveTextContent("s-lighthouse-fraction");
  expect(warning).toHaveTextContent(/objective/);
  expect(warning).not.toHaveTextContent("keeper's cottage");
});

test("text typed when a reply starts is kept in its field, the agent's other fields show, and the kept text is saved when the form is editable again", async () => {
  const stream = new FakeStream();
  const { saved, show } = open(draft(), { stream });
  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");

  show(draft({ replying: true, change: "Make the sky red", context: "The agent added this" }));
  await act(async () => stream.emit("branches"));

  await waitFor(() => expect(screen.getByRole("textbox", { name: "Context" })).toHaveValue("The agent added this"));
  expect(screen.getByRole("textbox", { name: "What to change" })).toHaveValue("Make the sky blue");
  expect(screen.getByRole("textbox", { name: "What to change" })).toBeDisabled();
  expect(saved).toHaveLength(0);

  show(draft({ replying: false, change: "Make the sky red", context: "The agent added this" }));
  await act(async () => stream.emit("branches"));

  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0]).toMatchObject({ change: "Make the sky blue", context: "The agent added this" });
  expect(screen.getByRole("textbox", { name: "What to change" })).toHaveValue("Make the sky blue");
});
