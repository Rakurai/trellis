import { act, screen, waitFor, within } from "@testing-library/react";
import { branchList, FakeStream, iteration, historyPage, renderStudio, workspaceRoutes } from "./testSupport";

test("the page follows branches and thread events and refetches everything after a reconnect", async () => {
  const stream = new FakeStream();
  let records = historyPage([iteration("i1")]);
  let branches = branchList();
  let thread: unknown[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/history": () => records,
      "GET /api/project/branches": () => branches,
      "GET /api/project/branches/main/thread": () => ({ id: "t1", branch: "main", parent: null, shared: 0, revision: 1, entries: thread }),
    }),
    { stream },
  );
  expect(await screen.findByRole("article", { name: "Change i1" })).toBeVisible();

  // Work started elsewhere and is running when the stream returns; the reconnect is the only signal, and the iteration keeps its id.
  records = historyPage([iteration("i2", { request: "Add rain", state: "running", phase: "executing", ended_at: null, lesson: null, actions: ["stop"] }), iteration("i1")]);
  await act(async () => stream.emit("ready"));
  expect(within(await screen.findByRole("article", { name: "Add rain" })).getByText("State: running")).toBeVisible();

  // It finishes while the stream is down again.
  records = historyPage([iteration("i2", { request: "Add rain" }), iteration("i1")]);
  await act(async () => stream.emit("ready"));
  await waitFor(() => expect(within(screen.getByRole("article", { name: "Add rain" })).getByText("State: finished")).toBeVisible());
  expect(screen.getAllByRole("article", { name: "Add rain" })).toHaveLength(1);

  branches = branchList({ branches: [...branchList().branches, { name: "grain", tip: "b", main: false, integrates: null, running: false, approvable: false }] });
  await act(async () => stream.emit("branches"));
  expect(await screen.findByRole("link", { name: "grain" })).toBeVisible();

  thread = [{ kind: "agent", id: "r1", message_id: "m1", text: "Done", state: "completed", failure: null }];
  await act(async () => stream.emit("thread", '{"branch":"main","revision":2}'));
  expect(await screen.findByText("Done")).toBeVisible();
});
