import { expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { EvidenceCard } from "./EvidenceCard";
import type { Change, StudioState, Tab } from "./studio";

const change: Change = {
  id: "C",
  summary: "New light",
  parent: "B",
  references: [],
  submission: { kind: "instruction", context: "" },
  eligible: true,
  artifact: "workflow.json",
  artifact_present: true,
  interrupted: false,
  queued: false,
  outcome: "completed",
  adapter: { name: "demo", revision: "1" },
  accepted_at: "2026-01-01T00:00:00Z",
  phase: "done",
  runs: [],
  observations: [],
  combined: [],
};
const state: StudioState = {
  project: { name: "test", path: "/p", adapter: "demo", activity_scope: "p" },
  service: false,
  agent: false,
  suggested_directory: "",
  limits: {},
  adapters: [],
  description: {},
  tabs: [],
  active: "a",
  changes: [change],
  activity: [],
  errors: [],
  workspaces: [],
};
const tab: Tab = { id: "a", title: "Morning", tip: "C", pending: null, draft: null, replying: false, external: false };
const view = (branch = tab, workflow = change) => (
  <EvidenceCard state={state} tab={branch} change={workflow} busy={false} saveDraft={vi.fn()} act={vi.fn()} />
);
const details = () => screen.queryByRole("button", { name: "Details" });

it("offers repair without calling a failed build ready when its artifact survived", () => {
  render(view(tab, { ...change, outcome: "failed" }));
  expect(screen.getByText("Build failed")).toBeVisible();
  expect(screen.getByText("Artifact retained")).toBeVisible();
  expect(screen.queryByText("Workflow ready")).toBeNull();
  expect(screen.getByRole("button", { name: "Fix this" })).toBeEnabled();
});

it("expands a pending result through completion then yields to the next result until explicitly opened", () => {
  const earlier = { ...tab, tip: "B" };
  const { rerender } = render(view(earlier));
  expect(details()).toBeNull();
  rerender(view({ ...earlier, pending: "C" }));
  expect(details()).toBeVisible();
  rerender(view());
  expect(details()).toBeVisible();
  rerender(view({ ...tab, tip: "D" }));
  expect(details()).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Expand" }));
  rerender(view({ ...tab, tip: "E" }));
  expect(details()).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Collapse" }));
  rerender(view());
  expect(details()).toBeNull();
});

it("keeps a retired copy's file and previews reachable from the published change and continues from a fresh copy", () => {
  const act = vi.fn(async () => {});
  const retired = {
    id: "w1",
    path: "/wf/Trellis/w1.json",
    parent: "B",
    tab: "a",
    published: "C",
    previews: ["/out/one.png"],
    available: true,
  };
  render(
    <EvidenceCard
      state={{ ...state, workspaces: [retired] }}
      tab={tab}
      change={change}
      busy={false}
      saveDraft={vi.fn()}
      act={act}
    />,
  );
  expect(screen.getByText(/Workspace retired/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Details" }));
  expect(screen.getByRole("link", { name: "Download retired workflow" })).toHaveAttribute(
    "href",
    "/api/file?path=%2Fwf%2FTrellis%2Fw1.json",
  );
  expect(screen.getByText(/Later saves in the retired copy have no effect/)).toBeVisible();
  expect(screen.getByRole("button", { name: /Select one.png/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Continue editing published workflow" }));
  expect(act).toHaveBeenCalledWith("workspace", { tab: "a", change: "C" });
});

it("names the branch when opening an editable copy", () => {
  const act = vi.fn(async () => {});
  render(<EvidenceCard state={state} tab={tab} change={change} busy={false} saveDraft={vi.fn()} act={act} />);
  fireEvent.click(screen.getByRole("button", { name: "Edit in ComfyUI" }));
  expect(act).toHaveBeenCalledWith("workspace", { tab: "a", change: "C" });
});

it("keeps the record being inspected open as new work arrives", () => {
  const { rerender } = render(view());
  fireEvent.click(screen.getByRole("button", { name: "Details" }));
  rerender(view({ ...tab, pending: "D" }));
  expect(screen.getByRole("link", { name: "Download workflow" })).toBeVisible();
});
