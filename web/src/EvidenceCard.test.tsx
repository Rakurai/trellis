import { renderProject as render } from "./renderProject";
import { expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { PictureProvider } from "./Pictures";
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
const card = () => screen.getByRole("article", { name: "Change C" });
const chevron = () => screen.getByRole("button", { name: /^(Expand|Collapse)$/ });
const shown = () => chevron().getAttribute("aria-expanded") === "true";
const detail = () => fireEvent.click(card());
const run = (id: string, count: number, outcome = "completed") =>
  ({
    id,
    origin: "execution",
    outcome,
    requested: count,
    accepted_at: "2026-01-01T00:00:00Z",
    samples: Array.from({ length: count }, (_, i) => ({ id: `${id}s${i + 1}`, number: i + 1, outcome })),
    outputs:
      outcome === "failed"
        ? []
        : Array.from({ length: count }, (_, i) => ({
            id: `${id}o${i + 1}`,
            sample: `${id}s${i + 1}`,
            path: `/out/${id}-${i + 1}.png`,
            media_type: "image/png",
          })),
  }) as unknown as Change["runs"][number];
// Runs arrive newest first.
const withRuns: Change = { ...change, runs: [run("r2", 1), run("r1", 2)] };

it("keeps the submitted title and shows the builder summary separately", () => {
  render(view(tab, { ...change, submission: { ...change.submission, summary: "Harbor" }, summary: "Added a pier" }));
  expect(screen.getByRole("button", { name: "Harbor" })).toBeVisible();
  expect(screen.getByText("Added a pier")).toBeVisible();
});

it("offers repair without calling a failed build ready when its artifact survived", () => {
  render(view(tab, {
    ...change,
    outcome: "failed",
    diagnostics: [{ category: "limit", message: "Builder turn allowance reached" }],
  }));
  expect(screen.getByText("Builder turn allowance reached")).toBeVisible();
  expect(screen.getByText("Build failed")).toBeVisible();
  expect(screen.getByText("Artifact retained")).toBeVisible();
  expect(screen.queryByText("Workflow ready")).toBeNull();
  expect(screen.getByRole("button", { name: "Fix this" })).toBeEnabled();
});

it("expands a pending result through completion then yields to the next result until explicitly opened", () => {
  const earlier = { ...tab, tip: "B" };
  const { rerender } = render(view(earlier));
  expect(shown()).toBe(false);
  rerender(view({ ...earlier, pending: "C" }));
  expect(shown()).toBe(true);
  rerender(view());
  expect(shown()).toBe(true);
  rerender(view({ ...tab, tip: "D" }));
  expect(shown()).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Expand" }));
  rerender(view({ ...tab, tip: "E" }));
  expect(shown()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Collapse" }));
  rerender(view());
  expect(shown()).toBe(false);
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
  detail();
  expect(screen.getByRole("link", { name: "Download retired workflow" })).toHaveAttribute(
    "href",
    "/api/file?path=%2Fwf%2FTrellis%2Fw1.json&project=%2Fexample",
  );
  expect(screen.getByText(/Later saves in the retired copy have no effect/)).toBeVisible();
  expect(screen.getByRole("button", { name: /Select one.png/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Continue editing published workflow" }));
  expect(act).toHaveBeenCalledWith("workspace", { tab: "a", change: "C" });
});

it("names the branch when opening an editable copy", () => {
  const act = vi.fn(async () => {});
  render(<EvidenceCard state={state} tab={tab} change={change} busy={false} saveDraft={vi.fn()} act={act} />);
  detail();
  fireEvent.click(screen.getByRole("button", { name: "Edit in ComfyUI" }));
  expect(act).toHaveBeenCalledWith("workspace", { tab: "a", change: "C" });
});

it("keeps the record being inspected open as new work arrives", () => {
  const { rerender } = render(view());
  detail();
  rerender(view({ ...tab, pending: "D" }));
  expect(screen.getByRole("link", { name: "Download workflow" })).toBeVisible();
});

it("keeps outputs selectable after closing the details of a previous change", () => {
  render(<PictureProvider>{view({ ...tab, tip: "Z" }, withRuns)}</PictureProvider>);
  fireEvent.click(chevron());
  detail();
  fireEvent.click(screen.getByRole("button", { name: "Less" }));
  expect(shown()).toBe(true);
  fireEvent.click(chevron());
  expect(shown()).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: /Select r1-2.png/ }));
  expect(screen.getByRole("button", { name: /r1-2.png/, pressed: true })).toBeInTheDocument();
});

it("opens details from the card body but not from its pictures or controls", async () => {
  render(view(tab, withRuns));
  fireEvent.click(screen.getAllByRole("button", { name: /^Select / })[0]!);
  expect(screen.queryByRole("link", { name: "Download workflow" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  const body = await screen.findByRole("article", { name: "Change C" });
  expect(screen.queryByRole("link", { name: "Download workflow" })).toBeNull();
  fireEvent.click(body);
  expect(screen.getByRole("link", { name: "Download workflow" })).toBeVisible();
});

it("branches independently at the tip and adds samples to that same change", () => {
  const act = vi.fn(async () => {});
  render(<EvidenceCard state={state} tab={tab} change={withRuns} busy={false} saveDraft={vi.fn()} act={act} />);
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Branch from here" }));
  expect(act).toHaveBeenCalledWith("open", { tip: "C", from: "a" });
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Generate more samples" }));
  fireEvent.change(screen.getByLabelText("Execute count"), { target: { value: "3" } });
  fireEvent.click(screen.getByRole("button", { name: "Generate" }));
  expect(act).toHaveBeenLastCalledWith("execute", { change: "C", count: 3 });
});

it("keeps the sample count editable while waiting for ComfyUI and renders only after approval", () => {
  const act = vi.fn(async () => {});
  const cardAt = (status: "starting" | "ready") => (
    <EvidenceCard state={{ ...state, comfyui: { status, url: "", message: null } }}
      tab={tab} change={withRuns} busy={false} saveDraft={vi.fn()} act={act} />
  );
  const { rerender } = render(cardAt("starting"));
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Generate more samples" }));
  fireEvent.change(screen.getByLabelText("Execute count"), { target: { value: "2" } });
  expect(screen.getByText("ComfyUI is starting…")).toBeVisible();
  expect(screen.getByRole("button", { name: "Generate" })).toBeDisabled();
  rerender(cardAt("ready"));
  expect(act).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Generate" }));
  expect(act).toHaveBeenCalledWith("execute", { change: "C", count: 2 });
});

it("keeps failed and unfinished evidence and its recovery visible in the preview", () => {
  const failed = { ...change, outcome: "failed", runs: [run("r1", 1, "failed")] } as unknown as Change;
  render(view(tab, failed));
  expect(screen.getByText("Build failed")).toBeVisible();
  expect(screen.getByText("Render failed")).toBeVisible();
  expect(screen.getByText("1 sample failed")).toBeVisible();
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
});

const comfy = { ...change, adapter: { name: "comfy-opt", revision: "1" } };
const seed = { path: "/5/inputs/seed", policy: "increment", start: 10 };

it.each([
  { randomness: [] },
  { randomness: [{ ...seed, policy: "fixed" }] },
  { randomness: [seed], frozen: [seed.path] },
])("offers a single render for comfy-opt without a variable source, even with a higher default", (controls) => {
  const act = vi.fn(async () => {});
  const workflow = { ...comfy, effective_controls: controls };
  render(<EvidenceCard state={{ ...state, project: { ...state.project!, defaults: { count: 4 } } }}
    tab={tab} change={workflow} busy={false} saveDraft={vi.fn()} act={act} />);
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Render one sample" }));
  expect(screen.getByText(/random or increment/i)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Generate" }));
  expect(act).toHaveBeenCalledWith("execute", { change: "C", count: 1 });
});

it("shows a failed render's cause without losing the original gallery or the ability to retry", () => {
  const failure = { ...run("r2", 2, "failed"), diagnostics: [{ category: "other" as const, message: "A cached repeat produced no new sample." }] };
  render(view(tab, { ...comfy, effective_controls: {}, runs: [failure, run("r1", 1)] }));
  expect(screen.getByText(/cached repeat/)).toBeVisible();
  expect(screen.getAllByRole("button", { name: /^Select / })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  expect(screen.queryByRole("menuitem", { name: "Generate more samples" })).toBeNull();
  fireEvent.click(screen.getByRole("menuitem", { name: "Render one sample" }));
  expect(screen.getByRole("button", { name: "Generate" })).toBeEnabled();
});

it("keeps additional samples available when one comfy-opt source can vary", () => {
  render(view(tab, { ...comfy, runs: withRuns.runs, effective_controls: {
    randomness: [seed, { ...seed, path: "/6/inputs/seed", policy: "random" }], frozen: [seed.path],
  } }));
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Generate more samples" }));
  expect(screen.getByLabelText("Execute count")).toBeEnabled();
});

it.each([1, 12, undefined])("reports a one-frame movie only for a verified count of one (%s)", frame_count => {
  const clip = run("r1", 1);
  const output = { id:"o1", sample:"r1s1", present:true, path:"clip.mp4", media_type:"video/mp4",
    media:{kind:"video",media_type:"video/mp4", duration_seconds:2.75, frame_count} };
  render(view(tab, {...change, runs:[{...clip, outputs:[output]}]}));
  if (!shown()) detail();
  const caption = screen.getByText(/2\.75/);
  if (frame_count === 1) expect(caption).toHaveTextContent(/1 frame/i);
  else expect(caption).not.toHaveTextContent(/1 frame/i);
});

it.each([
  ["none", /no edits/i],
  ["submitted", /unconfirmed/i],
  ["rejected", /rejected/i],
  ["applied", /applied/i],
] as const)("reports the latest batch disposition (%s) independently of the retained workflow", (batch, stage) => {
  render(view(tab, { ...change, outcome: "failed", builder_batch: batch }));
  expect(screen.getByText(stage)).toBeVisible();
  expect(screen.getByRole("button", { name: "Fix this" })).toBeEnabled();
});

it("distinguishes a construction render failure and retains the actual node and shape in the diagnosis", () => {
  const diagnostics = [
    {category:"dependency" as const, message:"Optional output unavailable"},
    {category:"candidate" as const, message:"Expected 48 channels, got 16", subject:"s1",
    details: { node:"7", class_type:"VideoLatent" } }];
  render(view(tab, { ...change, outcome:"failed", builder_batch:"applied", diagnostics:[{category:"dependency",message:"Earlier loader unavailable"},{run:"r1"}],
    runs: [{ ...run("r1", 1, "failed"), origin:"construction", diagnostics }] }));
  const cause = screen.getByText(/48 channels/);
  expect(cause).toHaveTextContent("VideoLatent");
  expect(cause).toHaveTextContent(/node 7/);
  expect(screen.getAllByText(/(?:execution|render).*fail/i).length).toBeGreaterThan(0);
  expect(screen.queryByText(/build.*fail/i)).toBeNull();
  detail();
  expect(screen.getByText(/Earlier loader unavailable/)).toBeVisible();
});

it("keeps a workflow with disconnected sources usable and shows its warning", () => {
  const warning = "Disconnected loader 4";
  render(view(tab, { ...change, warnings: [warning] }));
  expect(screen.getByText(warning)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Actions for New light" }));
  expect(screen.getByRole("menuitem", { name: "Generate samples" })).toBeEnabled();
});

it("offers Retry at the tip and allows a retained workflow to be revised from an earlier card", () => {
  const act = vi.fn(async () => {});
  const failed: Change = { ...change, outcome: "failed", builder_batch: "rejected" };
  const { unmount } = render(<EvidenceCard state={state} tab={tab} change={failed} busy={false} saveDraft={vi.fn()} act={act} />);
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(act).toHaveBeenLastCalledWith("draft", { tab: "a", kind: "retry", change: "C" });
  unmount();
  render(<EvidenceCard state={state} tab={{ ...tab, tip: "Z" }} change={failed} busy={false} saveDraft={vi.fn()} act={act} />);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Fix this" }));
  expect(act).toHaveBeenLastCalledWith("draft", { tab: "a", kind: "fix", change: "C" });
});

it.each([
  ["execution", /execution.*failed/i],
  [undefined, /execution.*unknown/i],
] as const)("preserves what is known of an execution without a retained run (%s)", (stage, status) => {
  render(view(tab, { ...change, outcome: "failed", builder_batch: "rejected", corrections: [{
    number: 1, started_at: change.accepted_at, stage, cause: { category: "candidate", message: "Bad shape" },
  }] }));
  expect(screen.getByText(status)).toBeVisible();
  expect(screen.getByText(/rejected/i)).toBeVisible();
});


it("distinguishes a validation correction from a failed render", () => {
  render(view(tab, { ...change, corrections: [{
    number: 1, started_at: change.accepted_at, stage: "validation", cause: { category: "candidate", message: "Bad shape" },
  }] }));
  expect(screen.queryByText(/execution.*failed/i)).toBeNull();
  expect(screen.getByText(/no render/i)).toBeVisible();
});
