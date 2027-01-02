import { expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { renderProject } from "./renderProject";
import { Workspace } from "./Workspace";
import type { StudioState } from "./studio";

it("switches navigation drawers by keyboard and returns focus to the original control", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  try {
    const state: StudioState = {
      project: { name: "test", path: "/nav", adapter: "demo", activity_scope: "nav" },
      tabs: [{ id: "a", title: "Morning", tip: null, pending: null, draft: null, replying: false, external: false }],
      active: "a", service: false, agent: false, suggested_directory: "", limits: {}, adapters: [],
      description: {}, changes: [], activity: [], errors: [], workspaces: [],
    };
    renderProject(<Workspace state={state} act={vi.fn()} busy={false} saveDraft={vi.fn()} />);
    const start = screen.getByRole("button", { name: "Branches" });
    start.focus();
    fireEvent.click(start);
    expect(screen.getByRole("navigation")).toBeInTheDocument();
    fireEvent.keyDown(window, { altKey: true, code: "Digit3" });
    await waitFor(() => expect(screen.getByRole("complementary")).toHaveFocus());
    fireEvent.click(screen.getByRole("button", { name: "Close Chat" }));
    await waitFor(() => expect(start).toHaveFocus());
  } finally {
    vi.unstubAllGlobals();
  }
});
