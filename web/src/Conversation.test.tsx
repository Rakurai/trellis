import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { branchList, branchView, openCard, openCardView, renderStudio, workspaceRoutes } from "./testSupport";

const thread = (entries: unknown[]) => ({ id: "t1", branch: "main", parent: null, shared: 0, revision: 1, entries });

test("attached and dropped files upload to the branch and are sent with the message", async () => {
  const uploaded: string[] = [];
  const sent: unknown[] = [];
  let entries: unknown[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/thread": () => thread(entries),
      "POST /api/project/branches/main/attachments": async (request) => {
        const file = (await request.formData()).get("file") as File;
        uploaded.push(file.name);
        return { id: `att-${file.name}`, name: file.name, media_type: file.type, size: file.size };
      },
      "POST /api/project/branches/main/thread/messages": async (request) => {
        const body = (await request.json()) as { text: string; attachments: string[] };
        sent.push(body);
        entries = [{ kind: "operator", id: "m1", text: body.text, attachments: body.attachments, sent_at: "2026-12-01T10:00:00Z" }];
        return { message_id: "m1", reply_id: "r1" };
      },
    }),
  );

  await userEvent.upload(await screen.findByLabelText("Attach files"), new File(["png"], "pose.png", { type: "image/png" }));
  fireEvent.drop(screen.getByRole("textbox", { name: "Message" }), { dataTransfer: { files: [new File(["{}"], "export.json", { type: "application/json" })] } });
  const staged = await screen.findByRole("list", { name: "Attached files" });
  expect(await within(staged).findByRole("img", { name: "pose.png" })).toHaveAttribute("src", "/api/project/attachments/att-pose.png");
  expect(await within(staged).findByRole("button", { name: "Remove export.json" })).toBeVisible();

  await userEvent.type(screen.getByRole("textbox", { name: "Message" }), "Make it like this");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));

  expect(uploaded).toEqual(["pose.png", "export.json"]);
  expect(sent).toEqual([{ text: "Make it like this", attachments: ["att-pose.png", "att-export.json"] }]);
  expect(await screen.findByText("Make it like this")).toBeVisible();
  expect(screen.queryByRole("list", { name: "Attached files" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
});

test("a reply can be stopped, and the unsent text stays with its branch", async () => {
  const stopped: string[] = [];
  const branches = branchList({
    branches: [
      { name: "main", tip: "a", main: true, integrates: null, running: false, approvable: false },
      { name: "grain", tip: "b", main: false, integrates: null, running: false, approvable: false },
    ],
  });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => branches,
      "GET /api/project/branches/grain/card": () => openCardView(),
      "GET /api/project/branches/grain/thread": () => ({ ...thread([]), branch: "grain" }),
      "GET /api/project/branches/main/thread": () => thread([{ kind: "agent", id: "r1", message_id: "m1", text: "Looking at it", state: "streaming", failure: null }]),
      "POST /api/project/branches/main/thread/replies/r1/stop": (request) => (stopped.push(request.url), null),
    }),
  );

  expect(await screen.findByText("Looking at it")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Stop" }));
  expect(stopped).toHaveLength(1);

  await userEvent.type(screen.getByRole("textbox", { name: "Message" }), "half a thought");
  await userEvent.click(screen.getByRole("link", { name: "grain" }));
  expect(await screen.findByRole("heading", { name: "grain" })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
  await userEvent.click(screen.getByRole("link", { name: "Main" }));
  expect(await screen.findByRole("textbox", { name: "Message" })).toHaveValue("half a thought");
});

test("a branch's conversation shows where the shared entries end", async () => {
  const operator = (id: string, text: string) => ({ kind: "operator", id, text, attachments: [], sent_at: "2026-12-01T10:00:00Z" });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => branchList({ branches: [branchView("main"), branchView("grain")] }),
      "GET /api/project/branches/grain/card": () => openCardView(),
      "GET /api/project/branches/grain/thread": () => ({ ...thread([operator("m1", "from Main"), operator("m2", "also from Main"), operator("m3", "only here")]), branch: "grain", parent: "main", shared: 2 }),
    }),
    { path: "/branch/grain" },
  );
  const divider = await screen.findByText("Shared with Main up to here");
  const texts = screen.getAllByText(/from Main|only here|Shared with/).map((node) => node.textContent);
  expect(texts).toEqual(["from Main", "also from Main", "Shared with Main up to here", "only here"]);
  expect(divider).toBeVisible();
});

const running = (branch: string) => ({ branch, started_at: new Date().toISOString() });
const noReply = (name: string) => ({ [`GET /api/project/branches/${name}/thread`]: () => ({ ...thread([]), branch: name }) });
const quiet = { "GET /api/project/row-kinds": () => ({ row_kinds: [] }), "GET /api/project/plugin-inputs": () => ({ inputs: [] }) };

test("while a reply runs the send area has one control, Stop, and no Send or Stop reply", async () => {
  const stopped: string[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/thread": () => thread([{ kind: "agent", id: "r1", message_id: "m1", text: "Looking at it", state: "streaming", failure: null }]),
      "POST /api/project/branches/main/thread/replies/r1/stop": (request) => (stopped.push(request.url), null),
    }),
  );
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  await within(conversation).findByText("Looking at it");
  expect(within(conversation).queryByRole("button", { name: "Send" })).toBeNull();
  expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
  await userEvent.click(within(conversation).getByRole("button", { name: "Stop" }));
  expect(stopped).toHaveLength(1);
});

test("a reply that is stopping shows Stop disabled, not Send", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/thread": () => thread([{ kind: "agent", id: "r1", message_id: "m1", text: "Looking at it", state: "stopping", failure: null }]),
    }),
  );
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  expect(await within(conversation).findByRole("button", { name: "Stop" })).toBeDisabled();
  expect(within(conversation).queryByRole("button", { name: "Send" })).toBeNull();
});

test.each([
  ["change", "main", openCard({ kind: "change", state: "running", started_at: new Date().toISOString() }), null],
  ["explore", "main", openCard({ kind: "experiment", state: "running", started_at: new Date().toISOString() }), null],
  [
    "integrate",
    "fold",
    openCard({ kind: "experiment", state: "running", started_at: new Date().toISOString(), integrates: { sha: "c".repeat(40), title: "Add film grain" } }),
    { sha: "c".repeat(40), title: "Add film grain" },
  ],
])("while an operation of kind %s runs on the branch the send area has one control, Stop, and it stops the operation", async (_kind, name, card, integrates) => {
  const branches = branchList({
    branches: [branchView("main"), ...(name === "main" ? [] : [branchView(name)])].map((branch) => (branch.name === name ? { ...branch, running: true, integrates } : branch)),
    run: running(name),
  });
  const studio = renderStudio(
    workspaceRoutes({
      ...quiet,
      ...noReply(name),
      "GET /api/project/branches": () => branches,
      [`GET /api/project/branches/${name}/card`]: () => openCardView({ open: card }),
      [`GET /api/project/branches/${name}/history`]: () => ({ branch: name, page: 1, next_page: null, items: [] }),
      [`POST /api/project/branches/${name}/card/stop`]: () => null,
    }),
    { path: `/branch/${name}` },
  );
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  const stop = await within(conversation).findByRole("button", { name: "Stop" });
  expect(within(conversation).queryByRole("button", { name: "Send" })).toBeNull();
  await userEvent.click(stop);
  expect(studio.calls).toContain(`POST /api/project/branches/${name}/card/stop`);
  expect(studio.calls.filter((call) => call.includes("thread/replies"))).toEqual([]);
});

test("an operation running on another branch leaves this conversation's control as Send", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches": () => branchList({ branches: [branchView("main"), branchView("grain", { running: true })], run: running("grain") }),
    }),
  );
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  await userEvent.type(await within(conversation).findByRole("textbox", { name: "Message" }), "hello");
  expect(within(conversation).getByRole("button", { name: "Send" })).toBeEnabled();
  expect(within(conversation).queryByRole("button", { name: "Stop" })).toBeNull();
});

test("when nothing runs the control reads Send, disabled until there is a draft", async () => {
  renderStudio(workspaceRoutes());
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  expect(await within(conversation).findByRole("button", { name: "Send" })).toBeDisabled();
  expect(within(conversation).queryByRole("button", { name: "Stop" })).toBeNull();
  await userEvent.type(within(conversation).getByRole("textbox", { name: "Message" }), "hello");
  expect(within(conversation).getByRole("button", { name: "Send" })).toBeEnabled();
});
