import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { type FakeVersionSeed } from "./fakeProposal";
import { type FakeEntry, fakeStudio } from "./fakeStudio";

const reference = {
  id: "reference-1",
  purpose: "palette",
  filename: "dusk.png",
  media_type: "image/png",
  size_bytes: 4,
  added_at: "2026-12-14T12:00:00Z",
};

async function open(proposal: FakeVersionSeed[] = [], entries: FakeEntry[] = []) {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" }, references: [reference], proposal, entries });
  const view = render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Proposal" });
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  return { studio, region, conversation, unmount: view.unmount, user: userEvent.setup() };
}

const versionList = (region: HTMLElement) => within(region).getByRole("list", { name: "Versions" });
const versionButtons = (region: HTMLElement) => within(versionList(region)).getAllByRole("button");
const readiness = (region: HTMLElement) => within(region).getByRole("region", { name: "Readiness" });

test("a version the agent drafts appears without a reload, while the displayed version, its selection and the operator's unsaved edits stay as they were", async () => {
  const { studio, region, user } = await open([{ seeds: [1], output_count: 1 }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });
  const seeds = within(region).getByRole("textbox", { name: "Seeds" });
  await user.clear(seeds);
  await user.type(seeds, "5, 6");

  act(() => {
    studio.agent.draft({ seeds: [9], output_count: 2 });
  });

  await waitFor(() => expect(versionButtons(region)).toHaveLength(2));
  expect(versionButtons(region)[0]).toHaveAccessibleName("Version 2222222 Not ready");
  expect(versionButtons(region)[1]).toHaveAttribute("aria-current", "true");
  expect(versionButtons(region)[0]).not.toHaveAttribute("aria-current");
  expect(within(region).getByRole("heading", { name: "Version 1111111" })).toBeVisible();
  expect(within(region).getByRole("textbox", { name: "Seeds" })).toHaveValue("5, 6");
});

test("each version says whether the agent drafted it or the operator saved it, in the list and beside the displayed version", async () => {
  const { studio, region, user } = await open([{ seeds: [1], output_count: 1 }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });
  expect(within(region).getByText("Saved by you")).toBeVisible();

  act(() => {
    studio.agent.draft({ seeds: [9] });
  });
  await waitFor(() => expect(versionButtons(region)).toHaveLength(2));

  const items = within(versionList(region)).getAllByRole("listitem");
  expect(within(items[0]!).getByText("Agent draft")).toBeVisible();
  expect(within(items[1]!).getByText("Your edit")).toBeVisible();
  await user.click(versionButtons(region)[0]!);
  expect(await within(region).findByRole("heading", { name: "Version 2222222" })).toBeVisible();
  expect(within(region).getByText("Drafted by the Studio Agent")).toBeVisible();
  expect(within(region).queryByText("Saved by you")).toBeNull();
});

test("with no version displayed yet, an agent draft is listed and announced but not displayed, and the form keeps what the operator entered", async () => {
  const { studio, region, user } = await open();
  await within(region).findByLabelText("Workflow file");
  const outputs = within(region).getByRole("spinbutton", { name: "Output count" });
  await user.type(outputs, "3");

  act(() => {
    studio.agent.draft({ seeds: [9] });
  });

  expect(await within(region).findByText("Version 1111111 was just drafted. Open it to review it.")).toBeVisible();
  expect(versionButtons(region)).toHaveLength(1);
  expect(within(region).queryByRole("heading", { name: /^Version / })).toBeNull();
  expect(within(region).getByRole("spinbutton", { name: "Output count" })).toHaveValue(3);

  await user.click(versionButtons(region)[0]!);
  expect(await within(region).findByRole("heading", { name: "Version 1111111" })).toBeVisible();
});

test("a client that missed the announcement converges on the stored versions when its stream returns", async () => {
  const { studio, region } = await open([{ seeds: [1], output_count: 1 }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });

  studio.events.drop();
  act(() => {
    studio.agent.draft({ seeds: [9] }, { announce: false });
  });
  expect(versionButtons(region)).toHaveLength(1);
  act(() => studio.events.reconnect(studio.thread.revision));

  await waitFor(() => expect(versionButtons(region)).toHaveLength(2));
  expect(within(region).getByRole("heading", { name: "Version 1111111" })).toBeVisible();
});

test("the workspace opens one project event stream for the thread and the proposal and closes it when it goes away", async () => {
  const { studio, region, unmount } = await open();
  await within(region).findByLabelText("Workflow file");

  expect(studio.events.opened).toBe(1);
  unmount();
  expect(studio.events.closed).toBe(1);
});

const savedNote = (version_id: string, created = true) => ({ kind: "draft_saved" as const, version_id, created });
const reply = (notes: FakeEntry["notes"], text = "I drafted a baseline."): FakeEntry[] => [
  { kind: "operator", id: "message-1", text: "Draft a baseline", subject: { kind: "integration" } },
  { kind: "agent", id: "reply-1", message_id: "message-1", text, state: "completed", failure: null, notes },
];

test("the thread tells the operator that a version exists, with its readiness from the proposal, and opening it displays it", async () => {
  const { region, conversation, user } = await open([{ seeds: [1] }, { source: "agent", seeds: [2] }], reply([savedNote("2".repeat(40))]));
  await within(region).findByRole("heading", { name: "Version 2222222" });
  await user.click(versionButtons(region)[1]!);
  expect(await within(region).findByRole("heading", { name: "Version 1111111" })).toBeVisible();

  const note = await within(conversation).findByRole("group", { name: "Draft of version 2222222" });
  expect(within(note).getByText("Drafted version 2222222")).toBeVisible();
  expect(within(note).getByText("Not ready")).toBeVisible();
  await user.click(within(note).getByRole("button", { name: "Open version 2222222" }));

  expect(await within(region).findByRole("heading", { name: "Version 2222222" })).toBeVisible();
  expect(versionButtons(region)[0]).toHaveAttribute("aria-current", "true");
});

test("a draft that changed nothing is reported as such, and a refused one in words with no version to open", async () => {
  const { conversation } = await open(
    [{ source: "agent", seeds: [2] }],
    reply([savedNote("1".repeat(40), false), { kind: "draft_refused", message: "The workflow is not a ComfyUI UI-format workflow." }]),
  );

  const unchanged = await within(conversation).findByRole("group", { name: "Draft of version 1111111" });
  expect(within(unchanged).getByText("No change. The draft matched version 1111111.")).toBeVisible();
  const refused = within(conversation).getByRole("group", { name: "Draft not saved" });
  expect(within(refused).getByText("The workflow is not a ComfyUI UI-format workflow.")).toBeVisible();
  expect(within(refused).queryByRole("button")).toBeNull();
});

test("the agent saying a version is ready changes nothing: only the studio's own assessment is shown", async () => {
  const { region, conversation } = await open(
    [{ source: "agent", seeds: [2], readiness: { kind: "incomplete", problems: [{ code: "slot_unbound", subject: "Structure", message: "Image input Structure has no reference bound." }] } }],
    reply([savedNote("1".repeat(40))], "Version 1111111 is ready to approve."),
  );

  await within(region).findByRole("heading", { name: "Version 1111111" });

  expect(within(readiness(region)).getByText("Not ready")).toBeVisible();
  expect(versionButtons(region)[0]).toHaveAccessibleName("Version 1111111 Not ready");
  const note = await within(conversation).findByRole("group", { name: "Draft of version 1111111" });
  expect(within(note).getByText("Not ready")).toBeVisible();
  expect(within(conversation).queryByText("Ready")).toBeNull();
  expect(within(region).queryByText("Ready")).toBeNull();
});
