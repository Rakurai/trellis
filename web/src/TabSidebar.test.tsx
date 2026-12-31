import { expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TabSidebar } from "./TabSidebar";
import type { StudioState, Tab } from "./studio";

const branch = (id: string, title: string, extra: Partial<Tab> = {}): Tab => ({ id, title, tip: null, pending: null, draft: null, replying: false, external: false, ...extra });

function setup() {
  const act = vi.fn(async () => {});
  const main = branch("t1", "Morning light", { draft: { draft_id: "d", revision: 1, source: {}, context: "" } as Tab["draft"] });
  const state = { tabs: [main, branch("t2", "Warmer sky", { basis: "c1", external: true })], archived: [branch("t3", "Old idea")], active: "t1", changes: [] } as unknown as StudioState;
  render(<TabSidebar state={state} act={act} busy={false} saveDraft={vi.fn()} tab={main} />);
  return act;
}

it("archives, restores and starts an empty branch through the guarded action, keeping a draft branch listed with its marks", async () => {
  const act = setup();
  expect(screen.getByText("Draft")).toBeInTheDocument();
  expect(screen.getByText("external")).toBeInTheDocument();
  expect(screen.getByText("based on c1")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Actions for Warmer sky" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Archive Warmer sky" }));
  expect(act).toHaveBeenCalledWith("archive", { tab: "t2" });
  fireEvent.click(screen.getByRole("button", { name: /Archived/ }));
  fireEvent.click(screen.getByRole("button", { name: "Restore Old idea" }));
  expect(act).toHaveBeenCalledWith("restore", { tab: "t3" });
  fireEvent.click(screen.getByRole("button", { name: "Actions for Morning light" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "New empty branch" }));
  expect(act).toHaveBeenCalledWith("open", { tip: null });
});

it("renames a branch only with a non-empty name", async () => {
  const act = setup();
  fireEvent.click(screen.getByRole("button", { name: "Actions for Warmer sky" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Rename Warmer sky" }));
  const box = screen.getByLabelText("Branch name");
  fireEvent.change(box, { target: { value: "  " } });
  expect(screen.getByRole("button", { name: "Rename" })).toBeDisabled();
  fireEvent.change(box, { target: { value: "Dusk" } });
  fireEvent.click(screen.getByRole("button", { name: "Rename" }));
  expect(act).toHaveBeenCalledWith("rename", { tab: "t2", title: "Dusk" });
});
