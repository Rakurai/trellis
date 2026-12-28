import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FakeStream, openCard, openCardView, renderStudio, workspaceRoutes, type Handler } from "./testSupport";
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

const row = (question_id: string, kind_id: string, text: string) => ({ question_id, kind_id, text, value: null, every_image: false });

const rows = () => [
  row("q-duration", "execution_duration", "How long did the execution take?"),
  row("q-warning-count", "warning_count", "How many warnings were logged during execution?"),
  row("q-subject-present", "subject_present", "Is a lighthouse visible?"),
  row("q-dominant-style", "dominant_style", "What is the dominant visual style?"),
  row("q-cottage-visible", "subject_present", "Is a keeper's cottage visible?"),
];

// The inputs Optimus's plugin declares (`clo schema plugin`); the page offers these and no others.
const declaredInputs = {
  inputs: [
    { name: "reference_image", kind: "file", destination: "refs/reference.png", media_types: ["image/png"], required: false },
    { name: "pose_images", kind: "directory", destination: "input/poses", media_types: ["image/png", "image/jpeg"], required: false },
  ],
};

type Removed = { question_id: string; text: string; summaries: string[] };
type Validation = { valid: boolean; errors: Record<string, unknown>[]; sample_count: number; removed: Removed[]; every_image_removed: Removed[] };
const verdict = (overrides: Partial<Validation> = {}): Validation => ({ valid: true, errors: [], sample_count: 2, removed: [], every_image_removed: [], ...overrides });
const error = (path: string, field: string | null, correction: string, question_id: string | null = null) => ({ path, code: "FIELD_VALUE", correction, field, question_id });

const draft = (overrides: Record<string, unknown> = {}) =>
  ({ ...openCard({ change: "Make the sky red" }), context: "The reference shows a lighthouse", sample_count: 2, rows: rows(), replying: false, ...overrides }) as unknown as OpenCard;

/** The studio with `card` open. `current` is what GET returns and changes with each save; `validation` answers the draft's validation. */
function open(card: OpenCard, options: { validation?: (saved: Record<string, unknown>[]) => Response | Validation; stream?: FakeStream; routes?: Record<string, Handler> } = {}) {
  const saved: Record<string, unknown>[] = [];
  let current = card;
  const studio = renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/card": () => openCardView({ open: current }),
      "GET /api/project/row-kinds": () => rowKinds,
      "GET /api/project/plugin-inputs": () => declaredInputs,
      "PUT /api/project/branches/main/card": async (request) => {
        const body = await request.json();
        saved.push(body);
        current = { ...current, ...body };
        return current;
      },
      "POST /api/project/branches/main/card/validate": () => (options.validation ?? ((all) => verdict({ sample_count: (all.at(-1)?.sample_count as number | undefined) ?? 2 })))(saved),
      ...options.routes,
    }),
    { stream: options.stream },
  );
  return { saved, studio, show: (next: OpenCard) => void (current = next) };
}

const rowsOf = async () => within(await screen.findByRole("list", { name: "How to judge it" })).getAllByRole("listitem") as [HTMLElement, HTMLElement, HTMLElement, HTMLElement, HTMLElement];

const submitRoute = { "POST /api/project/branches/main/card/submit": () => new Response(null, { status: 202 }) };
const submitted = (studio: { calls: string[] }) => studio.calls.filter((call) => call === "POST /api/project/branches/main/card/submit");

test("the draft shows its fields without a goal, saves the operator's edits, and saves removed and added rows by id", async () => {
  const { saved } = open(draft());

  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  expect(instruction).toHaveValue("Make the sky red");
  expect(screen.getByRole("textbox", { name: "Context" })).toHaveValue("The reference shows a lighthouse");
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toHaveValue(2);
  expect(screen.queryByText(/goal/i)).toBeNull();
  const [duration] = await rowsOf();
  expect(within(duration).getByRole("textbox", { name: "Question" })).toHaveValue("How long did the execution take?");

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");
  await userEvent.tab();
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ change: "Make the sky blue", context: "The reference shows a lighthouse", sample_count: 2 }));

  await userEvent.click(within((await rowsOf())[1]).getByRole("button", { name: "Remove row" }));
  await waitFor(() => expect((saved.at(-1)?.rows as { question_id: string }[]).map((each) => each.question_id)).toEqual(["q-duration", "q-subject-present", "q-dominant-style", "q-cottage-visible"]));

  await userEvent.click(screen.getByRole("button", { name: "Add row" }));
  await waitFor(() => expect(saved.at(-1)?.rows as unknown[]).toHaveLength(5));
  expect((saved.at(-1)?.rows as { question_id: string | null }[]).at(-1)?.question_id).toBeNull();
  expect(saved.at(-1)).toMatchObject({ change: "Make the sky blue" });
});

test("while an agent reply runs every field and control of the draft, Approve & Go included, is read-only until the reply ends", async () => {
  const stream = new FakeStream();
  const { show } = open(draft({ replying: true }), { stream });

  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  expect(instruction).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "Context" })).toBeDisabled();
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Add row" })).toBeDisabled();
  const [first] = await rowsOf();
  expect(within(first).getByRole("combobox", { name: "Row type" })).toBeDisabled();
  expect(within(first).getByRole("textbox", { name: "Question" })).toBeDisabled();
  expect(within(first).getByRole("button", { name: "Remove row" })).toBeDisabled();
  await screen.findByText(/Optimus will use 2 images/);
  const go = screen.getByRole("button", { name: "Approve & Go" });
  expect(go).toBeDisabled();

  show(draft({ replying: false }));
  await act(async () => stream.emit("branches"));

  await waitFor(() => expect(instruction).toBeEnabled());
  await waitFor(() => expect(go).toBeEnabled());
});

test("each supplied file is assigned to a declared input and saved in order, and an unassigned one says it is not sent", async () => {
  const files = [
    { attachment: "a1", name: "lighthouse.png", dest: null, input: null },
    { attachment: "a2", name: "pose.png", dest: null, input: "pose_images" },
  ];
  const { saved } = open(draft({ files }));

  const choose = await screen.findByRole("combobox", { name: "Input for lighthouse.png" });
  expect(choose).toHaveAccessibleDescription(/not sent/i);
  await waitFor(() => expect(screen.getByRole("combobox", { name: "Input for pose.png" })).toHaveDisplayValue("pose_images"));

  await userEvent.selectOptions(choose, "reference_image");

  await waitFor(() =>
    expect(saved.at(-1)?.files).toMatchObject([
      { attachment: "a1", input: "reference_image" },
      { attachment: "a2", input: "pose_images" },
    ]),
  );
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

// Deferred: Optimus's corrections are to arrive on the submit itself (INVALID_REQUEST). Until the studio returns them
// that way, this reads the validation the form shows today.
test("an error Optimus names for a field, a row, a file or the form is shown there with its correction, and the draft stays editable", async () => {
  const files = [{ attachment: "a2", name: "pose.png", dest: null, input: "pose_images" }];
  open(draft({ files }), {
    validation: () =>
      verdict({
        valid: false,
        errors: [
          error("instruction", "change", "Say what to change in a sentence or two."),
          error("context", "context", "Context is text."),
          error("sample_count", "sample_count", "Use a whole number of at least 1."),
          error("rubric_edits[0].definition.text", "row", "Ask about one property.", "q-warning-count"),
          { path: "inputs.pose_images[0]", code: "INVALID_FILE", correction: "Supply a PNG or JPEG image.", field: "files", question_id: null, attachment: "a2" },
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
  const pose = screen.getByRole("combobox", { name: "Input for pose.png" });
  expect(pose).toHaveAccessibleDescription(/Supply a PNG or JPEG image\./);
  expect(pose).toBeInvalid();
  const form = screen.getByRole("alert", { name: "Validation" });
  expect(form).toHaveTextContent("Steps run from 1 to 100.");
  expect(form).toHaveTextContent("execution_controls.steps");
  expect(form).not.toHaveTextContent("Supply a PNG or JPEG image.");
  expect(instruction).toBeEnabled();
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

test("Approve & Go clicked straight after typing sends the typed text, not the stored draft", async () => {
  let stored = "Make the sky red";
  let storedAtSubmit: string | null = null;
  const { saved } = open(draft(), {
    routes: {
      // The studio stores a save a moment after it arrives, as a real one does; the submit builds from what is stored then.
      "PUT /api/project/branches/main/card": async (request) => {
        const body = (await request.json()) as Record<string, unknown>;
        saved.push(body);
        await new Promise((resolve) => setTimeout(resolve, 150));
        stored = body.change as string;
        return { ...draft(), ...body };
      },
      "POST /api/project/branches/main/card/submit": () => {
        storedAtSubmit = stored;
        return new Response(null, { status: 202 });
      },
    },
  });
  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await waitFor(() => expect(go).toBeEnabled());

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");
  await userEvent.click(go);

  await waitFor(() => expect(storedAtSubmit).not.toBeNull());
  expect(storedAtSubmit).toBe("Make the sky blue");
});

// Deferred: this reads the validation the form fetches before submit. When the studio rejects at submit time, replace it
// with a submission the studio actually rejects.
test("Approve & Go does not send an edit Optimus then finds invalid", async () => {
  const { studio } = open(draft(), {
    routes: submitRoute,
    validation: (saved) =>
      saved.length === 0 ? verdict() : verdict({ valid: false, errors: [error("instruction", "change", "Say what to change in a sentence or two.")] }),
  });
  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await waitFor(() => expect(go).toBeEnabled());

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "x");
  await userEvent.click(go);

  await screen.findByText(/Say what to change in a sentence or two\./);
  expect(submitted(studio)).toHaveLength(0);
});

test("a failed save of the typed text launches nothing, and approving again sends the typed text", async () => {
  let failing = true;
  let stored = "Make the sky red";
  let storedAtSubmit: string | null = null;
  const { studio } = open(draft(), {
    routes: {
      "PUT /api/project/branches/main/card": async (request) => {
        if (failing) return new Response(null, { status: 500 });
        const body = (await request.json()) as Record<string, unknown>;
        stored = body.change as string;
        return { ...draft(), ...body };
      },
      "POST /api/project/branches/main/card/submit": () => {
        storedAtSubmit = stored;
        return new Response(null, { status: 202 });
      },
    },
  });
  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await waitFor(() => expect(go).toBeEnabled());

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");
  await userEvent.click(go);
  await screen.findByText("The studio did not save the draft.");
  await waitFor(() => expect(go).toBeEnabled());
  expect(submitted(studio)).toHaveLength(0);

  failing = false;
  await userEvent.click(go);

  await waitFor(() => expect(submitted(studio)).toHaveLength(1));
  expect(storedAtSubmit).toBe("Make the sky blue");
});
