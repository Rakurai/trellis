import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

/*
 * Slice #165, R1-R5. A result opens in the workspace region of the sidebar, workspace and conversation layout. Its
 * content is unchanged and is covered by the Result tests that already exist (Qualification, PartialResult, Position,
 * Interrupted); only its placement is claimed here. The location identifier of a result is `results/<attemptId>`, and
 * the backend decides that it exists (tests/test_result_location.py); this fake answers as the backend does.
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
  conversation_position: { kind: "unknown" },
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

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

function openResult(options: Parameters<typeof fakeStudio>[0] = {}) {
  visit("/results/a1");
  const studio = fakeStudio({ project: lighthouse, attempts: { a1: attempt }, ...options });
  render(<App api={studio.api} />);
  return studio;
}

test("the result opens in the workspace region between the sidebar and the conversation, not as a full page", async () => {
  openResult();

  const result = await screen.findByRole("region", { name: "Result" });
  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });
  const conversation = screen.getByRole("complementary", { name: "Conversation" });
  const workspace = screen.getByRole("main");
  expect(screen.getAllByRole("main")).toHaveLength(1);
  expect(workspace).toContainElement(result);
  expect(workspace).not.toContainElement(sidebar);
  expect(workspace).not.toContainElement(conversation);
  expect(sidebar.compareDocumentPosition(workspace) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(workspace.compareDocumentPosition(conversation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(conversation).getByRole("heading", { name: "Integration" })).toBeVisible();
  expect(within(result).getByText("All required checks passed")).toBeVisible();
  expect(within(result).getByRole("img", { name: "Output 1" })).toBeVisible();
});

test("viewing a result records its location, and the root address returns to it", async () => {
  const studio = openResult();
  await screen.findByRole("region", { name: "Result" });
  await waitFor(() => expect(studio.viewed).toEqual(["results/a1"]));

  visit("/");
  const returned = fakeStudio({ project: lighthouse, attempts: { a1: attempt }, location: "results/a1" });
  render(<App api={returned.api} />);

  await waitFor(() => expect(window.location.pathname).toBe("/results/a1"));
  expect((await screen.findAllByRole("region", { name: "Result" })).length).toBeGreaterThan(0);
});

test("a link naming no attempt is explained in the server's words inside the layout, and the project stays usable", async () => {
  visit("/results/nowhere");
  const studio = fakeStudio({ project: lighthouse, attempts: { a1: attempt } });
  render(<App api={studio.api} />);

  const workspace = await screen.findByRole("main");
  expect(await within(workspace).findByText("There is no attempt with that identifier.")).toBeVisible();
  expect(within(workspace).queryByRole("region", { name: "Result" })).not.toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
  expect(screen.getByRole("complementary", { name: "Conversation" })).toBeVisible();
  expect(within(screen.getByRole("navigation", { name: "Project sidebar" })).getByRole("link", { name: "Integration" })).toHaveAttribute(
    "href",
    "/integration",
  );
});

test("collapsing and expanding either side panel leaves the result in place, and the conversation still shows Integration", async () => {
  openResult();
  const user = userEvent.setup();
  const result = await screen.findByRole("region", { name: "Result" });
  const conversation = screen.getByRole("complementary", { name: "Conversation" });

  await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  expect(screen.getByRole("region", { name: "Result" })).toBe(result);
  await user.click(screen.getByRole("button", { name: "Hide conversation" }));
  expect(screen.getByRole("region", { name: "Result" })).toBe(result);
  expect(screen.getByRole("button", { name: "Show conversation" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Show conversation" }));
  await user.click(screen.getByRole("button", { name: "Expand sidebar" }));

  expect(screen.getByRole("region", { name: "Result" })).toBe(result);
  expect(within(conversation).getByRole("heading", { name: "Integration" })).toBeVisible();
  expect(window.location.pathname).toBe("/results/a1");
});

test("new activity on the event stream leaves the result and its address where they were", async () => {
  visit("/results/a1");
  const studio = fakeStudio({ project: lighthouse, attempts: { a1: attempt } });
  render(<App api={studio.api} events={studio.events.open} />);
  const result = await screen.findByRole("region", { name: "Result" });
  const conversation = screen.getByRole("complementary", { name: "Conversation" });
  const user = userEvent.setup();
  await user.type(await within(conversation).findByRole("textbox", { name: "Message" }), "Draw a lighthouse");
  await user.click(within(conversation).getByRole("button", { name: "Send" }));
  await within(conversation).findByText("Draw a lighthouse");

  await act(async () => studio.thread.stream("A reply arrives."));
  await act(async () => studio.agent.draft());

  expect(await within(conversation).findByText("A reply arrives.")).toBeVisible();
  expect(screen.getByRole("region", { name: "Result" })).toBe(result);
  expect(window.location.pathname).toBe("/results/a1");
});

test("the sidebar and header read as on Integration, and the way back to Integration works from the result", async () => {
  openResult();
  const user = userEvent.setup();
  const workspace = await screen.findByRole("main");
  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });

  expect(within(workspace).getByText("Main · empty")).toBeVisible();
  expect(within(workspace).getByRole("heading", { name: "lighthouse" })).toBeVisible();
  expect(within(sidebar).getByText("lighthouse")).toBeVisible();

  await user.click(within(sidebar).getByRole("link", { name: "Integration" }));

  await waitFor(() => expect(window.location.pathname).toBe("/integration"));
  expect(screen.queryByRole("region", { name: "Result" })).not.toBeInTheDocument();
  expect(await within(screen.getByRole("main")).findByText("Main · empty")).toBeVisible();
});
