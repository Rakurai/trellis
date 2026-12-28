import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FakeStream, openCard, openCardView, renderStudio, workspaceRoutes, type Handler } from "./testSupport";
import type { OpenCard } from "./queries";

const questions = [{ question_id: "width", text: "How wide is the image?" }];

const draft = (overrides: Record<string, unknown> = {}) =>
  ({ ...openCard({ change: "Make the sky red" }), context: "The reference shows a lighthouse", sample_count: 2, questions, inputs: { style: "/refs/style.png" }, ...overrides }) as unknown as OpenCard;

/** The studio with `card` open. `current` is what GET returns and changes with each save. */
function open(card: OpenCard, options: { stream?: FakeStream; routes?: Record<string, Handler> } = {}) {
  const saved: Record<string, unknown>[] = [];
  let current = card;
  const studio = renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/card": () => openCardView({ open: current }),
      "PUT /api/project/branches/main/card": async (request) => {
        const body = (await request.json()) as { files: { attachment: string; input: string | null }[] };
        saved.push(body);
        current = { ...current, ...body, files: body.files.map((file) => ({ ...file, name: "pose.png" })) } as OpenCard;
        return current;
      },
      ...options.routes,
    }),
    { stream: options.stream },
  );
  return { saved, studio, show: (next: OpenCard) => void (current = next) };
}

const submitRoute = { "POST /api/project/branches/main/card/submit": () => new Response(null, { status: 202 }) };
const submitted = (studio: { calls: string[] }) => studio.calls.filter((call) => call === "POST /api/project/branches/main/card/submit");

test("the draft shows its fields, and each save sends the whole draft with the defaults it keeps", async () => {
  const { saved } = open(draft());

  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  expect(instruction).toHaveValue("Make the sky red");
  expect(screen.getByRole("textbox", { name: "Context" })).toHaveValue("The reference shows a lighthouse");
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toHaveValue(2);
  expect(screen.getByRole("textbox", { name: "Text" })).toHaveValue("How wide is the image?");
  expect(within(screen.getByRole("list", { name: "Inputs from defaults" })).getByText("style: /refs/style.png")).toBeVisible();

  await userEvent.clear(instruction);
  await userEvent.type(instruction, "Make the sky blue");
  await userEvent.tab();
  await waitFor(() =>
    expect(saved.at(-1)).toMatchObject({
      kind: "change",
      change: "Make the sky blue",
      context: "The reference shows a lighthouse",
      sample_count: 2,
      files: [],
      questions,
      summaries: [],
      controls: {},
      reference: null,
      inputs: { style: "/refs/style.png" },
    }),
  );

  const count = screen.getByRole("spinbutton", { name: "Image count" });
  await userEvent.clear(count);
  await userEvent.type(count, "4");
  await userEvent.tab();
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ change: "Make the sky blue", sample_count: 4 }));
});

test("while an agent reply runs every field and control of the draft, Run included, is read-only until the reply ends", async () => {
  const stream = new FakeStream();
  const { show } = open(draft({ replying: true }), { stream });

  const instruction = await screen.findByRole("textbox", { name: "What to change" });
  expect(instruction).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "Context" })).toBeDisabled();
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Add files" })).toBeDisabled();
  const go = screen.getByRole("button", { name: "Approve & Go" });
  expect(go).toBeDisabled();

  show(draft({ replying: false }));
  await act(async () => stream.emit("branches"));

  await waitFor(() => expect(instruction).toBeEnabled());
  await waitFor(() => expect(go).toBeEnabled());
});

test("a file added from the picker is stored with the draft, assigned to a declared file input and saved in order", async () => {
  const { saved } = open(draft(), {
    routes: { "POST /api/project/branches/main/attachments": () => ({ id: "a9", name: "pose.png", media_type: "image/png", size: 3 }) },
  });
  await screen.findByRole("textbox", { name: "What to change" });

  await userEvent.upload(screen.getByLabelText("Add files"), new File(["png"], "pose.png", { type: "image/png" }));

  const choose = await screen.findByRole("combobox", { name: "Input for pose.png" });
  await waitFor(() => expect(saved.at(-1)?.files).toEqual([{ attachment: "a9", input: null }]));
  // Only the plugin's file inputs are offered: the directory input is not.
  expect(within(choose).getAllByRole("option").map((option) => option.textContent)).toEqual(["", "reference_image", "poses"]);

  await userEvent.selectOptions(choose, "reference_image");
  await waitFor(() => expect(saved.at(-1)?.files).toEqual([{ attachment: "a9", input: "reference_image" }]));
  expect(await screen.findByRole("img", { name: "pose.png" })).toBeVisible();

  await userEvent.click(screen.getByRole("button", { name: "Remove pose.png" }));
  await waitFor(() => expect(saved.at(-1)?.files).toEqual([]));
});

test("a file with no input chosen is not sent, and says so", async () => {
  const files = [{ attachment: "a1", name: "pose.png", input: null }];
  const { studio } = open(draft({ files }), { routes: submitRoute });

  await userEvent.click(await screen.findByRole("button", { name: "Approve & Go" }));

  expect(await screen.findByRole("combobox", { name: "Input for pose.png" })).toHaveAccessibleDescription(/Choose an input/);
  expect(submitted(studio)).toHaveLength(0);
});

test("an empty instruction is not sent", async () => {
  const { studio } = open(draft({ change: "" }), { routes: submitRoute });

  await userEvent.click(await screen.findByRole("button", { name: "Approve & Go" }));

  expect(await screen.findByText("Say what to change.")).toBeVisible();
  expect(submitted(studio)).toHaveLength(0);
});

test("fields Optimus names in its answer show beside them, and the draft stays editable", async () => {
  const refusal = { code: "INVALID_REQUEST", message: "The request has two problems.", fields: [{ field: "sample_count", message: "Use at most 8." }, { field: "inputs.poses", message: "Not an image." }] };
  open(draft({ refusal }));

  const count = await screen.findByRole("spinbutton", { name: "Image count" });
  expect(count).toHaveAccessibleDescription(/Use at most 8\./);
  expect(count).toBeInvalid();
  const answer = screen.getByRole("alert", { name: "Optimus's answer" });
  expect(answer).toHaveTextContent("INVALID_REQUEST");
  expect(answer).toHaveTextContent("inputs.poses: Not an image.");
  expect(screen.getByRole("textbox", { name: "What to change" })).toBeEnabled();
});

test("text typed when a reply starts is kept in its field, the studio's other fields show, and the kept text is saved when the form is editable again", async () => {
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

test("Run clicked straight after typing sends the typed text, not the stored draft", async () => {
  let stored = "Make the sky red";
  let storedAtSubmit: string | null = null;
  open(draft(), {
    routes: {
      // The studio stores a save a moment after it arrives, as a real one does; the submit builds from what is stored then.
      "PUT /api/project/branches/main/card": async (request) => {
        const body = (await request.json()) as Record<string, unknown>;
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

test("a failed save of the typed text launches nothing, and running again sends the typed text", async () => {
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

test("New change stores a draft from Optimus's form defaults and shows it for editing", async () => {
  let stored: OpenCard | null = null;
  const saved: Record<string, unknown>[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/card": () => openCardView({ open: stored }),
      "PUT /api/project/branches/main/card": async (request) => {
        const body = (await request.json()) as Record<string, unknown>;
        saved.push(body);
        stored = openCard({ ...body, files: [] }) as OpenCard;
        return stored;
      },
    }),
  );

  await userEvent.click(await screen.findByRole("button", { name: "New change" }));

  expect(await screen.findByRole("textbox", { name: "What to change" })).toHaveValue("");
  expect(saved).toMatchObject([
    {
      kind: "change",
      change: "",
      context: "",
      sample_count: 2,
      files: [],
      questions: [{ question_id: "width", text: "How wide is the image?" }],
      summaries: [],
      controls: {},
      reference: null,
      inputs: { style: "/refs/style.png" },
    },
  ]);
  expect(screen.queryByRole("button", { name: "New change" })).toBeNull();
  expect(screen.getByRole("spinbutton", { name: "Image count" })).toHaveValue(2);
});

test("New change is offered only where Optimus lists a change, and waits while a run is active", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => ({
        default_branch: "main",
        branches: [{ name: "main", origin: null, current: null, has_initial_artifact: false, default: true, actions: ["change"], running: true }],
        run: { branch: "main", started_at: new Date().toISOString() },
      }),
    }),
  );

  expect(await screen.findByRole("button", { name: "New change" })).toBeDisabled();
  expect(screen.getByText(/Optimus is running on main/)).toBeVisible();
});
