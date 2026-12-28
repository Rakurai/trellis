import { screen } from "@testing-library/react";
import { openCardView, openCard, renderStudio, workspaceRoutes } from "./testSupport";

const cardsOf = (card: ReturnType<typeof openCard>, extra: Parameters<typeof openCardView>[0] = {}) => ({ "GET /api/project/branches/main/card": () => openCardView({ open: card, ...extra }) });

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
