import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach } from "vitest";
import { branchList, card, cardsView, openCard, renderStudio, workspaceRoutes } from "./testSupport";

const cardsOf = (card: ReturnType<typeof openCard>, extra: Parameters<typeof cardsView>[0] = {}) => ({ "GET /api/project/branches/main/cards": () => cardsView({ open: card, ...extra }) });

afterEach(() => vi.useRealTimers());

test("the open card says the change, the goal and the files in words, and Submit and Cancel act on the branch", async () => {
  const card = openCard({
    change: "Use a red tint",
    goal_words: ["Judged on tint: how red the image is", "Must show a lighthouse"],
    files: [{ attachment: "att1", dest: "input/pose.png" }],
  });
  const studio = renderStudio(workspaceRoutes({ ...cardsOf(card), "POST /api/project/branches/main/card/submit": () => null, "DELETE /api/project/branches/main/card": () => new Response(null, { status: 204 }) }));

  const open = await screen.findByRole("region", { name: "Open card" });
  expect(open).toHaveTextContent("Use a red tint");
  expect(open).toHaveTextContent("Judged on tint: how red the image is");
  expect(open).toHaveTextContent("Must show a lighthouse");
  expect(open).toHaveTextContent("input/pose.png");

  await userEvent.click(screen.getByRole("button", { name: "Submit" }));
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(studio.calls).toContain("POST /api/project/branches/main/card/submit");
  expect(studio.calls).toContain("DELETE /api/project/branches/main/card");
});

test("an experiment with no idea says it explores on its own", async () => {
  renderStudio(workspaceRoutes(cardsOf(openCard({ kind: "experiment", change: "", goal_words: ["Judged on grain"] }))));
  expect(await screen.findByText("Explore toward the goal on its own.")).toBeVisible();
});

test("Submit is disabled with its reason while another branch runs", async () => {
  renderStudio(
    workspaceRoutes({
      ...cardsOf(openCard()),
      "GET /api/project/branches": () =>
        branchList({
          branches: [
            { name: "main", tip: "a", main: true, integrates: null, running: false, approvable: false },
            { name: "grain", tip: "b", main: false, integrates: null, running: true, approvable: false },
          ],
          run: { branch: "grain", started_at: "2026-12-01T10:00:00Z" },
        }),
    }),
  );
  expect(await screen.findByRole("button", { name: "Submit" })).toBeDisabled();
  expect(screen.getByText(/Another branch is running \(grain\)/)).toBeVisible();
  const list = screen.getByRole("list", { name: "Branches" });
  expect(list.children[0]).toHaveTextContent("Main");
  expect(list.children[1]).toHaveTextContent("grainRunning");
});

test("a running card counts the time in the browser and the new cards of an experiment, and Stop asks the studio to stop", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date("2026-12-01T10:02:14Z") });
  const running = openCard({ kind: "experiment", state: "running", started_at: "2026-12-01T10:00:00Z", new_cards: 3 });
  const studio = renderStudio(workspaceRoutes({ ...cardsOf(running), "POST /api/project/branches/main/card/stop": () => null }));

  expect(await screen.findByText("Working, 2 min 14 s")).toBeVisible();
  expect(screen.getByText("3 new cards")).toBeVisible();
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(screen.getByText("Working, 2 min 15 s")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Submit" })).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Stop" }));
  expect(studio.calls).toContain("POST /api/project/branches/main/card/stop");
});

test("a failed card shows the studio's message, Submit again and Cancel", async () => {
  const error = { code: "DIRTY_CHECKOUT", message: "The checkout has uncommitted changes." };
  renderStudio(workspaceRoutes(cardsOf(openCard({ state: "failed", error }))));
  expect(await screen.findByText("The checkout has uncommitted changes.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Submit again" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
});

test("an interrupted run reads as stopped by the operator", async () => {
  renderStudio(workspaceRoutes(cardsOf(openCard({ kind: "experiment", state: "failed", error: { code: "interrupted", message: "Interrupted" }, new_cards: 2 }))));
  expect(await screen.findByText("Stopped by the operator. 2 new cards kept.")).toBeVisible();
  expect(screen.queryByText("Interrupted")).toBeNull();
  expect(screen.getByRole("button", { name: "Submit again" })).toBeVisible();
});

test.each([
  ["says nothing for a plain commit", { stop_reason: "change committed", scoring_error: null }, null],
  ["gives Optimus's reason when it adds something", { stop_reason: "Reached the goal", scoring_error: null }, "Last run: Reached the goal"],
  ["always shows a scoring error", { stop_reason: "change committed", scoring_error: "The judge was offline." }, "Scoring failed: The judge was offline."],
])("the last run %s", async (_name, last_run, shown) => {
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/cards": () => cardsView({ cards: [card()], last_run }) }));
  await screen.findByRole("article", { name: "Add film grain" });
  if (shown) expect(screen.getByText(shown)).toBeVisible();
  else expect(screen.queryByText(/Last run|Scoring failed/)).toBeNull();
});
