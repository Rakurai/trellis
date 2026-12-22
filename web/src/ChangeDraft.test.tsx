import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FakeStream, openCard, openCardView, optimusRefusal, renderStudio, workspaceRoutes, type Handler } from "./testSupport";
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

test("the draft shows what to change, context and image count, rows from the schema with the controls their kinds give, and no goal", async () => {
  open(draft());

  expect(await screen.findByRole("textbox", { name: "What to change" })).toHaveValue("Make the sky red");
  expect(screen.getByRole("textbox", { name: "Context" })).toHaveValue("The reference shows a lighthouse");
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toHaveValue(2);
  expect(screen.queryByText(/goal/i)).toBeNull();
  const [duration, , subject, , cottage] = await rowsOf();
  expect(within(duration).getByRole("combobox", { name: "Row type" })).toHaveDisplayValue("Execution duration");
  expect(within(duration).getByRole("textbox", { name: "Question" })).toHaveValue("How long did the execution take?");
  expect(within(subject).getByRole("checkbox", { name: "Must be true for every image" })).toBeChecked();
  expect(within(cottage).getByRole("combobox", { name: "Row type" })).toHaveDisplayValue("Named subject is visible");
  const kinds = within(duration).getByRole("combobox", { name: "Row type" });
  expect(within(kinds).getAllByRole("option").map((option) => option.textContent)).toEqual(["Execution duration", "Warnings logged", "Named subject is visible", "Dominant visual style"]);
});

// R1 (#387): a row's value has no place in a change request, so the form offers no control for it. Supersedes the
// Value assertions the test above held for bounded numbers, allowed values and kinds with none.
test("no row of a change draft offers a Value control, whatever its kind bounds or allows, and a stored value is not shown", async () => {
  open(draft({ rows: [{ ...row("q-duration", "execution_duration", "How long?"), value: 12 }, { ...row("q-dominant-style", "dominant_style", "Which style?"), value: "illustrated" }] }));

  await rowsOf();
  expect(screen.queryByRole("spinbutton", { name: "Value" })).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Value" })).toBeNull();
  expect(screen.queryByDisplayValue("12")).toBeNull();
  expect(screen.queryByDisplayValue("illustrated")).toBeNull();
  expect(screen.queryByText("seconds")).toBeNull();
});

// Every field of the saved form that Approve & Go carries in the request. `tests/test_approve_and_go.py` holds the same
// list and shows the request carries each one.
const SENT_FORM_FIELDS = ["change", "context", "sample_count", "rows[].kind_id", "rows[].text", "rows[].every_image", "files[].input"];

/** The paths of `form` whose value differs from `before`, with row and file indexes written `[]`. */
function changedFields(before: unknown, after: unknown, path = ""): string[] {
  if (Array.isArray(before) && Array.isArray(after)) {
    return after.flatMap((each, at) => changedFields(before[at], each, `${path}[]`));
  }
  if (before !== null && after !== null && typeof before === "object" && typeof after === "object") {
    return Object.keys(after).flatMap((key) => changedFields((before as Record<string, unknown>)[key], (after as Record<string, unknown>)[key], path === "" ? key : `${path}.${key}`));
  }
  return Object.is(before, after) ? [] : [path];
}

// R4 (#387, PRD D1 "exactly what the operator sees"): the form must not show a control the request cannot carry.
test("every control the form shows saves a field the request carries", async () => {
  const files = [{ attachment: "a1", name: "lighthouse.png", dest: null, input: null }];
  const { saved } = open(draft({ files }));
  await rowsOf();
  const unsaved = { change: "Make the sky red", context: "The reference shows a lighthouse", sample_count: 2, rows: rows(), files };
  const lastSaved = () => JSON.stringify(saved.at(-1) ?? null);
  const used: string[] = [];

  /** Set one control to a new value, leave it, and return the form fields that saving it changed. */
  const set = async (control: HTMLElement) => {
    const before = saved.at(-1) ?? unsaved;
    const was = lastSaved();
    const role = control.getAttribute("role") ?? control.tagName.toLowerCase();
    if (control instanceof HTMLSelectElement) {
      const other = [...control.options].find((option) => option.value !== control.value && option.value !== "");
      await userEvent.selectOptions(control, other?.value ?? "");
    } else if (control instanceof HTMLInputElement && control.type === "checkbox") {
      await userEvent.click(control);
    } else if (control instanceof HTMLInputElement && control.type === "number") {
      await userEvent.clear(control);
      await userEvent.type(control, "7");
    } else {
      await userEvent.clear(control);
      await userEvent.type(control, "changed");
    }
    await userEvent.tab();
    await waitFor(() => expect(lastSaved()).not.toBe(was), { timeout: 2000 });
    const changed = changedFields(before, saved.at(-1));
    used.push(...changed.map((field) => `${control.getAttribute("aria-label") ?? control.id}:${role}:${field}`));
    return changed;
  };
  const stray = async (control: HTMLElement) => (await set(control)).filter((field) => !SENT_FORM_FIELDS.includes(field));

  const strays: string[] = [];
  for (const name of ["What to change", "Context"]) strays.push(...(await stray(screen.getByRole("textbox", { name }))));
  strays.push(...(await stray(screen.getByRole("spinbutton", { name: "Image count" }))));
  strays.push(...(await stray(await screen.findByRole("combobox", { name: /^Input for / }))));
  for (let at = 0; at < 5; at += 1) {
    // Every control of the row except its type, then the type, which can change what else the row shows.
    const controls = () => [...(within(screen.getByRole("list", { name: "How to judge it" })).getAllByRole("listitem")[at] as HTMLElement).querySelectorAll<HTMLElement>("input, select")];
    const isType = (control: HTMLElement) => ((control as HTMLInputElement).labels?.[0]?.textContent ?? "").startsWith("Row type");
    for (const control of controls().filter((each) => !isType(each))) strays.push(...(await stray(control)));
    const type = controls().find(isType);
    if (type) strays.push(...(await stray(type)));
  }

  expect(strays, `controls on the form save fields the request does not carry (${used.join(", ")})`).toEqual([]);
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

test("a stored row value is kept when another field is edited and cleared when the row's type changes", async () => {
  const { saved } = open(draft({ rows: [{ ...row("q-duration", "execution_duration", "How long?"), value: 12 }] }));
  const question = within((await rowsOf())[0]).getByRole("textbox", { name: "Question" });

  await userEvent.clear(question);
  await userEvent.type(question, "How long did it run?");
  await userEvent.tab();
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0]?.rows).toMatchObject([{ question_id: "q-duration", text: "How long did it run?", value: 12 }]);

  await userEvent.selectOptions(within((await rowsOf())[0]).getByRole("combobox", { name: "Row type" }), "warning_count");
  await waitFor(() => expect(saved).toHaveLength(2));
  expect(saved[1]?.rows).toMatchObject([{ question_id: "q-duration", kind_id: "warning_count", value: null }]);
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

const submitRoute = { "POST /api/project/branches/main/card/submit": () => new Response(null, { status: 202 }) };
const submitted = (studio: { calls: string[] }) => studio.calls.filter((call) => call === "POST /api/project/branches/main/card/submit");

test("the submit control reads Approve & Go, sends the draft to the studio when pressed and no longer says it is unavailable", async () => {
  const { studio } = open(draft(), { routes: submitRoute });

  const go = await screen.findByRole("button", { name: "Approve & Go" });
  expect(screen.queryByRole("button", { name: "Submit" })).toBeNull();
  expect(screen.queryByText(/not available yet/)).toBeNull();
  await waitFor(() => expect(go).toBeEnabled());
  await userEvent.click(go);

  await waitFor(() => expect(submitted(studio)).toHaveLength(1));
});

test("Approve & Go waits while a supplied file has no input", async () => {
  const unassigned = [{ attachment: "a1", name: "lighthouse.png", dest: null, input: null }];
  open(draft({ files: unassigned }), { routes: submitRoute });
  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await screen.findByText(/Optimus will use 2 images/);
  expect(go).toBeDisabled();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Input for lighthouse.png" }), "reference_image");
  await waitFor(() => expect(go).toBeEnabled());
});

test("Approve & Go stays disabled while Optimus finds the draft invalid", async () => {
  const { studio } = open(draft(), {
    routes: submitRoute,
    validation: () => verdict({ valid: false, errors: [error("instruction", "change", "Say what to change in a sentence or two.")] }),
  });

  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await screen.findByText(/Say what to change in a sentence or two\./);
  expect(go).toBeDisabled();
  expect(submitted(studio)).toHaveLength(0);
});

test("what Optimus answered to a change it did not complete is shown in its words with the lesson, and the draft stays editable", async () => {
  const refusal = {
    code: "CHANGE_ABANDONED",
    category: "abandonment",
    stage: "execution",
    message: "The change could not produce a candidate that runs within the repair allowance.",
    guidance: "No commit was made. Send the change again with a narrower instruction, using the lesson.",
    lesson: "Every attempt stopped at node 14 with a latent size mismatch.",
    last_durable: "5c7e9a1b3d5f70829a4c6e8f0b2d4f6a8c0e1b3d",
    errors: [],
  };
  open(draft({ refusal }));

  const answer = await screen.findByRole("alert", { name: "Optimus's answer" });
  expect(answer).toHaveTextContent("CHANGE_ABANDONED");
  expect(answer).toHaveTextContent(refusal.message);
  expect(answer).toHaveTextContent(refusal.guidance);
  expect(answer).toHaveTextContent(refusal.lesson);
  expect(screen.getByRole("textbox", { name: "What to change" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Approve & Go" })).toBeVisible();
});

test("each supplied file is assigned to one of the declared inputs and no other, an unassigned file says it is not sent, and an error Optimus puts on a file shows on that file", async () => {
  const files = [
    { attachment: "a1", name: "lighthouse.png", dest: null, input: null },
    { attachment: "a2", name: "pose.png", dest: null, input: "pose_images" },
  ];
  const { saved } = open(draft({ files }), {
    validation: () =>
      verdict({
        valid: false,
        errors: [{ path: "inputs.pose_images[0]", code: "INVALID_FILE", correction: "Supply a PNG or JPEG image.", field: "files", question_id: null, attachment: "a2" }],
      }),
  });

  const choose = await screen.findByRole("combobox", { name: "Input for lighthouse.png" });
  await waitFor(() => expect(within(choose).getAllByRole("option").map((option) => option.textContent)).toEqual(["", "reference_image", "pose_images"]));
  expect(choose).toHaveAccessibleDescription(/not sent/i);
  const pose = screen.getByRole("combobox", { name: "Input for pose.png" });
  expect(pose).toHaveDisplayValue("pose_images");
  await waitFor(() => expect(pose).toHaveAccessibleDescription(/Supply a PNG or JPEG image\./));
  expect(pose).toBeInvalid();
  expect(screen.queryByRole("alert", { name: "Validation" })).toBeNull();

  await userEvent.selectOptions(choose, "reference_image");

  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0]?.files).toMatchObject([
    { attachment: "a1", input: "reference_image" },
    { attachment: "a2", input: "pose_images" },
  ]);
});

test("a row whose kind leaves boolean is saved without its every-image choice", async () => {
  const { saved } = open(draft());
  const [, , lighthouse] = await rowsOf();
  expect(within(lighthouse).getByRole("checkbox", { name: "Must be true for every image" })).toBeChecked();

  await userEvent.selectOptions(within(lighthouse).getByRole("combobox", { name: "Row type" }), "dominant_style");

  await waitFor(() => expect(saved).toHaveLength(1));
  expect((saved[0]?.rows as { question_id: string }[])[2]).toMatchObject({ question_id: "q-subject-present", kind_id: "dominant_style", every_image: false });
});

test("unchecking the every-image choice says, before Approve & Go, that its summary goes too", async () => {
  open(draft(), {
    validation: (saved) =>
      saved.length === 0 ? verdict() : verdict({ every_image_removed: [{ question_id: "q-subject-present", text: "Is a lighthouse visible?", summaries: ["s-lighthouse-fraction"] }] }),
  });
  const [, , lighthouse] = await rowsOf();
  expect(screen.queryByRole("status", { name: "Removed rows" })).toBeNull();

  await userEvent.click(within(lighthouse).getByRole("checkbox", { name: "Must be true for every image" }));

  const warning = await screen.findByRole("status", { name: "Removed rows" });
  expect(warning).toHaveTextContent("Is a lighthouse visible?");
  expect(warning).toHaveTextContent("s-lighthouse-fraction");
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
  expect(screen.getByRole("alert", { name: "Validation" })).toHaveTextContent("execution_controls.steps");
  expect(screen.getByRole("alert", { name: "Validation" })).toHaveTextContent("FIELD_VALUE");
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

test("removing a row says, before submit, that its summary goes too and names no objective, which a change draft has not", async () => {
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
  expect(warning).not.toHaveTextContent(/objective/);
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

test("Approve & Go is disabled while a reply runs and enabled when it ends", async () => {
  const stream = new FakeStream();
  const { show } = open(draft({ replying: true }), { stream });
  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await screen.findByText(/Optimus will use 2 images/);
  expect(go).toBeDisabled();

  show(draft({ replying: false }));
  await act(async () => stream.emit("branches"));

  await waitFor(() => expect(go).toBeEnabled());
});

test("Approve & Go does not submit after the save of the typed text failed, and tries the save again", async () => {
  let puts = 0;
  const { studio } = open(draft(), {
    routes: {
      ...submitRoute,
      "PUT /api/project/branches/main/card": async () => {
        puts += 1;
        return new Response(null, { status: 500 });
      },
    },
  });
  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  const go = await screen.findByRole("button", { name: "Approve & Go" });
  await waitFor(() => expect(go).toBeEnabled());

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");
  await userEvent.tab();
  await waitFor(() => expect(puts).toBe(1));
  await screen.findByText("The studio did not save the draft.");
  await userEvent.click(go);

  await waitFor(() => expect(puts).toBeGreaterThanOrEqual(2));
  await waitFor(() => expect(go).toBeEnabled());
  expect(submitted(studio)).toHaveLength(0);
});
