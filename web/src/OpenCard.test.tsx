import { screen } from "@testing-library/react";
import { openCardView, openCard, iteration, historyPage, renderStudio, workspaceRoutes } from "./testSupport";

const cardsOf = (card: ReturnType<typeof openCard>, extra: Parameters<typeof openCardView>[0] = {}) => ({ "GET /api/project/branches/main/card": () => openCardView({ open: card, ...extra }) });

test("a failed card shows the studio's message, Submit again and Cancel", async () => {
  const error = { code: "DIRTY_CHECKOUT", message: "The checkout has uncommitted changes." };
  renderStudio(workspaceRoutes(cardsOf(openCard({ kind: "experiment", state: "failed", error }))));
  expect(await screen.findByText("The checkout has uncommitted changes.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Submit again" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
});

test("the last run always shows a scoring error", async () => {
  const last_run = { stop_reason: "change committed", scoring_error: "The judge was offline." };
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/card": () => openCardView({ last_run }), "GET /api/project/branches/main/history": () => historyPage([iteration("i1", { request: "Add film grain" })]) }));
  await screen.findByRole("article", { name: "Add film grain" });
  expect(screen.getByText("Scoring failed: The judge was offline.")).toBeVisible();
});

test("a change that is running shows its form read-only with the elapsed time and Stop, and no Approve & Go", async () => {
  renderStudio(
    workspaceRoutes({
      ...cardsOf(openCard({ state: "running", started_at: new Date().toISOString() })),
      "GET /api/project/row-kinds": () => ({ row_kinds: [] }),
      "GET /api/project/plugin-inputs": () => ({ inputs: [] }),
    }),
  );
  expect(await screen.findByRole("textbox", { name: "What to change" })).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent(/Working, /);
  expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Approve & Go" })).toBeNull();
});
