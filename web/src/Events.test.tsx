import { act, screen } from "@testing-library/react";
import { branchList, openCardView, FakeStream, openCard, recordCard, recordsPage, renderStudio, workspaceRoutes } from "./testSupport";

test("the page follows branches and thread events and refetches everything after a reconnect", async () => {
  const stream = new FakeStream();
  let cards = openCardView({ open: openCard({ state: "running", started_at: "2026-12-01T10:00:00Z" }) });
  let records = recordsPage([recordCard()]);
  let branches = branchList();
  let thread: unknown[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/card": () => cards,
      "GET /api/project/branches/main/records": () => records,
      "GET /api/project/branches": () => branches,
      "GET /api/project/branches/main/thread": () => ({ id: "t1", branch: "main", parent: null, shared: 0, revision: 1, entries: thread }),
    }),
    { stream },
  );
  expect(await screen.findByRole("region", { name: "Open card" })).toBeVisible();

  // The run finished and a card landed while no event reached the page; the stream's return is the only signal.
  cards = openCardView();
  records = recordsPage([recordCard(), recordCard({ commit: "9".repeat(40), request: "Add rain" })]);
  await act(async () => stream.emit("ready"));
  expect(await screen.findByRole("article", { name: "Add rain" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Open card" })).toBeNull();

  branches = branchList({ branches: [...branchList().branches, { name: "grain", tip: "b", main: false, integrates: null, running: false, approvable: false }] });
  await act(async () => stream.emit("branches"));
  expect(await screen.findByRole("link", { name: "grain" })).toBeVisible();

  thread = [{ kind: "agent", id: "r1", message_id: "m1", text: "Done", state: "completed", failure: null }];
  await act(async () => stream.emit("thread", '{"branch":"main","revision":2}'));
  expect(await screen.findByText("Done")).toBeVisible();
});
