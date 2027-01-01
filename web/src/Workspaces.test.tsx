import { renderProject as render } from "./renderProject";
import { expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { Workspaces } from "./Workspaces";
import type { Json, StudioState, Tab } from "./studio";

const tabOf = (id: string, extra: Json = {}): Tab =>
  ({
    id,
    title: id === "a" ? "Morning" : "Evening",
    tip: "C",
    pending: null,
    draft: null,
    replying: false,
    external: false,
    ...extra,
  }) as Tab;
const copy = (id: string, extra: Json = {}) => ({
  id,
  path: `/wf/Trellis/${id}.json`,
  parent: "C",
  previews: [],
  available: true,
  ...extra,
});

const stateOf = (workspaces: Json[], tabs: Tab[] = [tabOf("a"), tabOf("b")]) =>
  ({
    project: { name: "test", path: "/p", adapter: "demo", settings: { comfyui_url: "http://127.0.0.1:8200" } },
    tabs,
    archived: [],
    active: "a",
    changes: [{ id: "C", summary: "New light" }],
    workspaces,
  }) as unknown as StudioState;

const show = (state: StudioState, act = vi.fn(async () => {}), all = false) =>
  render(<Workspaces state={state} act={act} busy={false} saveDraft={vi.fn()} all={all} />);

const copies = [
  copy("own", { tab: "a" }),
  copy("elsewhere", { tab: "b" }),
  copy("legacy"),
  copy("retired", { tab: "a", published: "D" }),
];

it("lists only this branch's active copies, and every active copy with legacy ones on request", () => {
  const first = show(stateOf(copies));
  expect(screen.getByRole("region", { name: "Editable copy own.json" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Editable copy elsewhere.json" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Editable copy legacy.json" })).toBeNull();
  first.unmount();
  show(stateOf(copies), undefined, true);
  for (const name of ["own", "elsewhere", "legacy"])
    expect(screen.getByRole("region", { name: `Editable copy ${name}.json` })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Editable copy retired.json" })).toBeNull();
});

it("names the parent, exact path and ComfyUI link, and reviews a preview on this branch", () => {
  const act = vi.fn(async () => {});
  show(stateOf([copy("own", { tab: "a", previews: ["/out/p.png"] })]), act);
  expect(screen.getByText(/Based on New light · C/)).toBeVisible();
  expect(screen.getByText("/wf/Trellis/own.json")).toBeVisible();
  expect(screen.getByRole("link", { name: "Open ComfyUI" })).toHaveAttribute("href", "http://127.0.0.1:8200");
  expect(screen.queryByText(/new branch from the original basis/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Review this preview" }));
  expect(act).toHaveBeenCalledWith("prepare", { tab: "a", workspace: "own", path: "/out/p.png" });
});

it("says a review splits when the branch advanced or is occupied, and leaves the branch alone", () => {
  show(stateOf([copy("own", { tab: "a" })], [tabOf("a", { tip: "D" })]));
  expect(screen.getByText(/new branch from the original basis \(Morning has moved on\)/)).toBeVisible();
});

it("shows Loam's refusal as a limitation instead of hiding the copy", async () => {
  const act = vi.fn(async () => Promise.reject(new Error("The preview has no recorded graph.")));
  show(stateOf([copy("own", { tab: "a", previews: ["/out/p.png"] })]), act);
  fireEvent.click(screen.getByRole("button", { name: "Review this preview" }));
  expect(await screen.findByText("Review unavailable: The preview has no recorded graph.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Review saved workflow" })).toBeEnabled();
});

it("allows one review of a copy at a time, whether in flight or already a draft", () => {
  const act = vi.fn(() => new Promise<void>(() => {}));
  const flying = show(stateOf([copy("own", { tab: "a" })]), act);
  fireEvent.click(screen.getByRole("button", { name: "Review saved workflow" }));
  fireEvent.click(screen.getByRole("button", { name: "Review saved workflow" }));
  expect(act).toHaveBeenCalledTimes(1);
  flying.unmount();
  show(stateOf([copy("own", { tab: "a" })], [tabOf("a", { draft: { workspace: "own" } })]));
  expect(screen.getByText("Under review on Morning")).toBeVisible();
  expect(screen.getByRole("button", { name: "Review saved workflow" })).toBeDisabled();
});
