import { renderProject as render } from "./renderProject";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act as flush, fireEvent, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { PictureDrawer, PictureProvider, PictureTile } from "./Pictures";
import type { Picture } from "./pictureData";
import { DraftEditor, SAVE_DELAY } from "./DraftEditor";
import { stringifyExact } from "./numbers";
import { type Json, type StudioState, type Tab, type Upload, StudioFailure, inspectMedia, projectUploads, upload } from "./studio";

vi.mock("./studio", async (original) => ({
  ...(await original<typeof import("./studio")>()),
  upload: vi.fn(),
  projectUploads: vi.fn(),
  inspectMedia: vi.fn(async () => ({kind: "image", media_type: "image/png"})),
}));

type Ack = { draft_id: string; revision: number };

const STATE = { changes: [], description: { measurements: [] }, limits: {}, project: null } as unknown as StudioState;

const draftOf = (extra: Json = {}): Json => ({
  draft_id: "d1",
  revision: 1,
  source: { kind: "instruction", instruction: "" },
  parent: null,
  references: [],
  context: "",
  summary: "",
  inputs: {},
  controls: { randomness: [], frozen: [] },
  execution: null,
  rubric: { questions: [], summaries: [] },
  review: null,
  ...extra,
});
const tabOf = (draft: Json): Tab => ({ id: "t1", title: "T", tip: null, pending: null, draft, replying: false }) as Tab;

/** A save the test settles by hand, so ordering is deterministic. */
function pendingSaves() {
  const calls: { draft: Json; settle: (ack: Ack) => void; fail: (error: Error) => void }[] = [];
  const saveDraft = vi.fn(
    (_tab: string, draft: Json) =>
      new Promise<Ack>((resolve, reject) => {
        calls.push({ draft, settle: resolve, fail: reject });
      }),
  );
  return { calls, saveDraft };
}

const setup = (
  draft: Json,
  saveDraft = vi.fn(
    async (_tab: string, saved: Json): Promise<Ack> => ({
      draft_id: String(saved.draft_id),
      revision: Number(saved.revision) + 1,
    }),
  ),
  options: { failed?: string[]; failedOverrides?: string[]; picture?: Picture; state?: StudioState; register?: (settle: (() => Promise<boolean>) | null) => void } = {},
) => {
  const act = vi.fn(async () => {});
  const client = new QueryClient();
  const view = (next: Json, state = options.state ?? STATE) => (
    <QueryClientProvider client={client}>
      <PictureProvider>
      {options.picture && <>
        <PictureTile picture={options.picture} gallery={[options.picture]} />
        <PictureDrawer />
      </>}
      <DraftEditor
        state={state}
        act={act}
        busy={false}
        saveDraft={saveDraft}
        tab={{ ...tabOf(next), failed_inputs: options.failed, failed_overrides: options.failedOverrides }}
        register={options.register}
      />
      </PictureProvider>
    </QueryClientProvider>
  );
  const rendered = render(view(draft));
  return {
    act,
    saveDraft,
    unmount: rendered.unmount,
    rerender: (next: Json, state?: StudioState) => rendered.rerender(view(next, state)),
  };
};

const settleTimers = () => flush(async () => void (await vi.advanceTimersByTimeAsync(SAVE_DELAY)));
const tick = () => flush(async () => void (await vi.advanceTimersByTimeAsync(0)));
const approve = () => screen.getByRole("button", { name: /Approve/ });
const summary = () => screen.getByRole("textbox", { name: "Summary" });

beforeEach(() => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.mocked(upload).mockReset();
  vi.mocked(projectUploads).mockReset();
});

it("keeps typing unsaved when a save is refused and does not approve it", async () => {
  const refusal = new StudioFailure([{ field: "summary", message: "Too long" }]);
  const saveDraft = vi.fn(async (): Promise<Ack> => Promise.reject(refusal));
  const { act } = setup(draftOf({ source: { kind: "instruction", instruction: "Add a kite" } }), saveDraft);
  fireEvent.change(summary(), { target: { value: "x" } });
  await settleTimers();
  expect(screen.getByRole("status")).toHaveTextContent("Not saved");
  expect(summary()).toHaveValue("x");
  expect(screen.getAllByText("Too long")).toHaveLength(1);
  fireEvent.click(approve());
  await tick();
  expect(saveDraft).toHaveBeenCalledTimes(2);
  expect(act).not.toHaveBeenCalled();
});

it("approves the complete visible draft only after every delayed save is acknowledged", async () => {
  const { calls, saveDraft } = pendingSaves();
  const { act } = setup(draftOf({ source: { kind: "instruction", instruction: "Add a kite" } }), saveDraft);
  fireEvent.change(summary(), { target: { value: "a" } });
  await settleTimers();
  fireEvent.change(summary(), { target: { value: "ab" } });
  await settleTimers();
  expect(saveDraft).toHaveBeenCalledTimes(1);
  fireEvent.click(approve());
  await tick();
  expect(act).not.toHaveBeenCalled();

  await flush(async () => calls[0]?.settle({ draft_id: "d1", revision: 2 }));
  await tick();
  expect(saveDraft).toHaveBeenCalledTimes(2);
  expect(calls[1]?.draft).toMatchObject({ summary: "ab", revision: 2 });
  expect(act).not.toHaveBeenCalled();

  await flush(async () => calls[1]?.settle({ draft_id: "d1", revision: 3 }));
  await tick();
  expect(act).toHaveBeenCalledWith("submit", {
    tab: "t1",
    draft: expect.objectContaining({ draft_id: "d1", revision: 3, summary: "ab" }),
  });
});

it("holds approval of a run while managed ComfyUI starts, enables it when ready and never submits by itself", async () => {
  const comfy = (status: "starting" | "ready"): StudioState => ({
    ...STATE,
    comfyui: { status, url: "http://localhost", message: null },
  });
  const running = draftOf({
    source: { kind: "instruction", instruction: "Add a kite" },
    execution: { count: 1, scoring: "original", inputs: {} },
  });
  const { act, rerender } = setup(running, undefined, { state: comfy("starting") });
  expect(approve()).toBeDisabled();
  expect(screen.getByText(/ComfyUI is starting/)).toBeInTheDocument();

  rerender(running, comfy("ready"));
  await tick();
  expect(approve()).toBeEnabled();
  expect(screen.queryByText(/ComfyUI is starting/)).not.toBeInTheDocument();
  expect(act).not.toHaveBeenCalled();

  rerender({ ...running, revision: 2, execution: null }, comfy("starting"));
  expect(approve()).toBeEnabled();
});

it("ignores an older refresh, adopts a newer one and starts over on a replacement draft", async () => {
  const { rerender } = setup(draftOf({ summary: "mine" }));
  fireEvent.change(summary(), { target: { value: "mine!" } });
  await settleTimers();
  expect(summary()).toHaveValue("mine!");

  rerender(draftOf({ summary: "stale", revision: 1 }));
  await tick();
  expect(summary()).toHaveValue("mine!");

  rerender(draftOf({ summary: "from agent", revision: 3 }));
  await tick();
  expect(summary()).toHaveValue("from agent");

  rerender(draftOf({ draft_id: "d2", summary: "fresh", revision: 1 }));
  await tick();
  expect(summary()).toHaveValue("fresh");
});

it("sends a seed above the safe integer range digit for digit and refuses one above uint64", async () => {
  const randomness = [{ path: "/seed", policy: "fixed", start: "1" }];
  const { saveDraft } = setup(draftOf({ controls: { randomness, frozen: [] } }));
  const start = screen.getByRole("textbox", { name: "Start" });
  fireEvent.change(start, { target: { value: "9007199254740993" } });
  await settleTimers();
  expect(saveDraft).toHaveBeenCalledTimes(1);
  expect(saveDraft.mock.calls[0]?.[1]).toMatchObject({
    controls: { randomness: [{ path: "/seed", start: "9007199254740993" }] },
  });

  fireEvent.change(start, { target: { value: "18446744073709551616" } });
  expect(start).toHaveValue("9007199254740993");
  expect(screen.getByText(/from 0 to 18446744073709551615/)).toBeInTheDocument();
});

it("keeps large integers in a typed patch exact", async () => {
  const { saveDraft } = setup(draftOf({ source: { kind: "edits", edits: [] } }));
  fireEvent.change(screen.getByRole("textbox", { name: "JSON Patch" }), {
    target: { value: '[{"op":"replace","path":"/1/seed","value":9007199254740993}]' },
  });
  await settleTimers();
  const edits = (saveDraft.mock.calls[0]?.[1].source as Json).edits;
  expect(stringifyExact(edits)).toContain("9007199254740993");
});

const imported = (review: Json, extra: Json = {}) =>
  draftOf({
    source: { kind: "import", handle: "h" },
    prepare_source: { path: "/w.json" },
    review: { handle: "h", unresolved: [], controls: {}, ...review },
    ...extra,
  });

it("retries an unavailable import review from the saved project source before approval", async () => {
  const path = ".trellis/attachments/example/test.json";
  const { act } = setup(imported(
    { handle: null, unresolved: [{ field: "source.path", message: "Retry when ready." }] },
    { source: { kind: "import", handle: null }, prepare_source: { path }, reviewed_source: { path } },
  ));
  expect(approve()).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Refresh review" }));
  await tick();
  expect(act).toHaveBeenCalledWith("prepare", expect.objectContaining({ tab: "t1", path, draft_id: "d1" }));
});

it("blocks approval while an input is unresolved", () => {
  setup(imported({ unresolved: [{ field: "inputs.image", message: "Needs a file." }] }));
  expect(approve()).toBeDisabled();
});

it("refuses to publish a candidate without a fresh execution scored by the reviewed rubric", async () => {
  const candidate = (execution: Json | null) => imported({}, { source: { kind: "candidate", handle: "h" }, execution });
  const first = setup(candidate({ count: 1, inputs: {}, scoring: "none" }));
  expect(approve()).toBeDisabled();
  first.unmount();
  const second = setup(candidate(null));
  expect(approve()).toBeDisabled();
  second.unmount();
  setup(candidate({ count: 4, inputs: {}, scoring: "original" }));
  expect(approve()).toBeEnabled();
  const review = screen.getByLabelText("Review before approval");
  fireEvent.click(within(review).getByText(/Review details/));
  await tick();
  expect(review).toHaveTextContent("render 1 sample");
});

it("lets the workspace settle a debounced save before leaving, and reports failure while keeping the edit", async () => {
  let settle: (() => Promise<boolean>) | null = null;
  const saveDraft = vi.fn(async (): Promise<Ack> => Promise.reject(new Error("offline")));
  const act = vi.fn(async () => {});
  render(
    <DraftEditor
      state={STATE}
      act={act}
      busy={false}
      saveDraft={saveDraft}
      tab={tabOf(draftOf())}
      register={(next) => {
        settle = next;
      }}
    />,
  );
  fireEvent.change(summary(), { target: { value: "typed" } });
  let left = true;
  await flush(async () => {
    left = (await settle?.()) ?? true;
  });
  expect(saveDraft).toHaveBeenCalledTimes(1);
  expect(left).toBe(false);
  expect(summary()).toHaveValue("typed");
});

it("shows the chosen preview as an unscored reference with its capture, and explains operational routing", () => {
  setup(
    imported(
      {
        artifact: "/cap/wf.json",
        companions: [
          { role: "reference_image", path: "/out/p.png" },
          { role: "layout", path: "/cap/layout.json" },
        ],
        diff: [{ action: "modify", path: "wf.json", patch: "-a\n+b" }],
      },
      {
        source: { kind: "candidate", handle: "h" },
        reviewed_source: { path: "/ws/w1.json" },
        workspace: "w1",
        execution: { count: 1, inputs: {}, scoring: "original" },
      },
    ),
  );
  expect(screen.getByRole("img", { name: "Reference preview" })).toHaveAttribute(
    "src",
    "/api/file?path=%2Fout%2Fp.png&project=%2Fexample",
  );
  expect(screen.getByText(/never scored/)).toBeVisible();
  expect(screen.getByText("Companions: layout /cap/layout.json")).toBeVisible();
  expect(screen.getByText(/Capture h.*source \/ws\/w1.json/)).toBeVisible();
  expect(screen.getByText(/operational, not creative edits/)).toBeVisible();
});

it("states the separate branch a workspace review was opened on", () => {
  const draft = imported(
    {},
    {
      source: { kind: "candidate", handle: "h" },
      workspace: "w1",
      parent: "B",
      execution: { count: 1, inputs: {}, scoring: "original" },
    },
  );
  render(
    <DraftEditor
      state={withParent}
      act={vi.fn()}
      busy={false}
      saveDraft={vi.fn()}
      tab={{ ...tabOf(draft), parent_tab: "a" }}
    />,
  );
  expect(screen.getByText(/a separate branch based on B, the workspace's original basis/)).toBeVisible();
});

it("allows approval of a review with no blockers", () => {
  setup(imported({}));
  expect(approve()).toBeEnabled();
});

it("holds approval until the operator picks a policy, even the one proposed", async () => {
  const proposed = [{ path: "/seed", policy: "fixed" }];
  const chosen = [{ path: "/seed", policy: "fixed", start: "0" }];
  setup(
    imported(
      {
        controls: { randomness: proposed },
        unresolved: [{ field: "controls.randomness.0.policy", message: "Choose a policy." }],
      },
      { controls: { randomness: chosen, frozen: [] } },
    ),
  );
  expect(approve()).toBeDisabled();
  fireEvent.mouseDown(screen.getByRole("combobox", { name: "Policy" }));
  fireEvent.click(screen.getByRole("option", { name: "fixed" }));
  expect(approve()).toBeEnabled();
});

const withParent = { ...STATE, changes: [{ id: "c1", artifact: "wf.json" }] } as unknown as StudioState;
const editsDraft = () => draftOf({ source: { kind: "edits", edits: [] }, parent: "c1" });
const patch = () => screen.getByRole("textbox", { name: "JSON Patch" });
const sourceSelect = () => screen.getByRole("button", { name: "Describe" });
const openParent = () => {
  fireEvent.click(screen.getByText("Parent workflow"));
};

it("reads the parent workflow only once opened and retries a failed read only on request", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response("", { status: 500 }))
    .mockResolvedValueOnce(new Response("workflow text", { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  setup(editsDraft(), undefined, { state: withParent });
  await tick();
  expect(fetchMock).not.toHaveBeenCalled();
  openParent();
  await tick();
  await tick();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0]?.[0]).toContain("wf.json");
  expect(screen.getByText(/Not available \(500\)/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await tick();
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(screen.getByText("workflow text")).toBeInTheDocument();
});

it("cancels an unfinished parent read when the editor goes away", async () => {
  let signal: AbortSignal | null | undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn((_url: string, init?: RequestInit) => {
      signal = init?.signal;
      return new Promise<Response>(() => {});
    }),
  );
  const { unmount } = setup(editsDraft(), undefined, { state: withParent });
  openParent();
  await tick();
  expect(signal?.aborted).toBe(false);
  unmount();
  await tick();
  expect(signal?.aborted).toBe(true);
});

it("keeps an invalid JSON Patch and its error, and holds the source and navigation until it is corrected", async () => {
  let settle: (() => Promise<boolean>) | null = null;
  const { saveDraft } = setup(editsDraft(), undefined, {
    register: (next) => {
      settle = next;
    },
  });
  fireEvent.change(patch(), { target: { value: "[{" } });
  expect(patch()).toHaveValue("[{");
  expect(screen.getByText(/Correct the patch or discard it/)).toBeInTheDocument();
  expect(sourceSelect()).toBeDisabled();
  expect(approve()).toBeDisabled();
  let left = true;
  await flush(async () => {
    left = (await settle?.()) ?? true;
  });
  expect(left).toBe(false);

  fireEvent.change(patch(), { target: { value: "[]" } });
  expect(sourceSelect()).toBeEnabled();
  await flush(async () => {
    left = (await settle?.()) ?? false;
  });
  expect(left).toBe(true);
  fireEvent.click(sourceSelect());
  await settleTimers();
  expect(saveDraft.mock.calls.at(-1)?.[1].source).toMatchObject({ kind: "instruction" });
});

it("lets the operator discard an invalid JSON Patch to return to the last valid edits", () => {
  setup(draftOf({ source: { kind: "edits", edits: [{ op: "remove", path: "/1" }] }, parent: "c1" }));
  const valid = (patch() as HTMLTextAreaElement).value;
  fireEvent.change(patch(), { target: { value: "[{" } });
  fireEvent.click(screen.getByRole("button", { name: "Discard invalid patch" }));
  expect(patch()).toHaveValue(valid);
  expect(sourceSelect()).toBeEnabled();
});

it("asks before replacing a filled instruction or exact edits with the other mode", async () => {
  const { saveDraft } = setup(draftOf({ source: { kind: "instruction", instruction: "Cool the shadows" } }));
  fireEvent.click(screen.getByRole("button", { name: "Exact edit" }));
  expect(screen.getByText("Replace this instruction?")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await settleTimers();
  expect(saveDraft).not.toHaveBeenCalled();
  expect(screen.getByRole("textbox", { name: "Instruction" })).toHaveValue("Cool the shadows");
  fireEvent.click(screen.getByRole("button", { name: "Exact edit" }));
  fireEvent.click(screen.getByRole("button", { name: "Replace" }));
  await settleTimers();
  expect(saveDraft.mock.calls.at(-1)?.[1].source).toEqual({ kind: "edits", edits: [] });
});

const inUse = { ...STATE, project: { path: "p1" } } as unknown as StudioState;
const uploadDraft = () =>
  draftOf({
    inputs: { a: [{ location: "external", path: "/x" }] },
    execution: { count: 1, inputs: { b: [{ location: "external", path: "/y" }] }, scoring: "original" },
  });
const stored = (name: string): Upload => ({
  name,
  path: `comfy/input/${name}`,
  id: "1",
  media_type: "image/png",
  size: 1,
});
/** An upload the test completes by hand. */
const deferred = () => {
  let finish: (value: Upload) => void = () => {};
  const promise = new Promise<Upload>((resolve) => {
    finish = resolve;
  });
  vi.mocked(upload).mockImplementationOnce(() => promise);
  return finish;
};
const choose = (title: string, index = 0) => {
  const section = screen.getByRole("region", { name: title });
  fireEvent.click(within(section).getAllByRole("button", { name: "Upload file" })[index]!);
  const input = section.querySelector('input[type="file"]');
  if (!input) throw new Error("The file input is missing.");
  fireEvent.change(input, { target: { files: [new File(["x"], "n.png")] } });
  return section;
};
const lastSaved = (saveDraft: ReturnType<typeof setup>["saveDraft"]) => saveDraft.mock.calls.at(-1)?.[1];

it("keeps two independent uploads that finish in reverse order, with unrelated edits between them", async () => {
  const finishA = deferred();
  const finishB = deferred();
  const { saveDraft } = setup(draftOf({ source: {kind:"instruction",instruction:"Blend"}, inputs: { image: { path: "/x" }, mask: { path: "/y" } } }), undefined, {
    state: inUse,
  });
  expect(approve()).toBeEnabled();
  const section = choose("Build inputs");
  choose("Build inputs", 1);
  fireEvent.change(within(section).getByDisplayValue("/x"), { target: { value: "/typed" } });
  fireEvent.change(summary(), { target: { value: "typed meanwhile" } });
  await flush(async () => finishB(stored("two.png")));
  await settleTimers();
  expect(approve()).toBeDisabled();
  await flush(async () => finishA(stored("one.png")));
  await settleTimers();
  expect(lastSaved(saveDraft)).toMatchObject({
    inputs: {
      image: [{ path: "/typed" }, { path: "comfy/input/one.png" }],
      mask: [{ path: "/y" }, { path: "comfy/input/two.png" }],
    },
    summary: "typed meanwhile",
  });
  expect(vi.mocked(upload).mock.calls.map((call) => call[1])).toEqual(["p1", "p1"]);
});

it("drops an upload whose input was removed and re-added under the same name", async () => {
  const finish = deferred();
  const { saveDraft } = setup(uploadDraft(), undefined, { state: inUse });
  const section = choose("Build inputs");
  fireEvent.click(within(section).getByRole("button", { name: "Remove input" }));
  fireEvent.change(within(section).getByRole("textbox", { name: "Input name" }), { target: { value: "a" } });
  fireEvent.click(within(section).getByRole("button", { name: "Add input" }));
  await flush(async () => finish(stored("late.png")));
  await tick();
  await settleTimers();
  expect(lastSaved(saveDraft)?.inputs).toEqual({ a: [{ location: "external", path: "" }] });
});

it("drops an upload when the project changes or the editor goes away", async () => {
  const first = deferred();
  const { saveDraft, rerender, unmount } = setup(uploadDraft(), undefined, { state: inUse });
  choose("Build inputs");
  rerender(uploadDraft(), { ...STATE, project: { path: "p2" } } as unknown as StudioState);
  await flush(async () => first(stored("moved.png")));
  await tick();
  await settleTimers();
  expect(saveDraft).not.toHaveBeenCalled();

  const second = deferred();
  choose("Build inputs");
  unmount();
  await flush(async () => second(stored("gone.png")));
  await tick();
  await settleTimers();
  expect(saveDraft).not.toHaveBeenCalled();
});

it("keeps the build file and its render override visible under the same name before approval", async () => {
  const original = { location: "project", path: "portrait.png" };
  const alternate = { location: "project", path: "alternate.png" };
  setup(
    draftOf({
      source: { kind: "instruction", instruction: "Adjust the light" },
      inputs: { portrait: original },
      controls: { images: { "2": "portrait" } },
      execution: { count: 4, inputs: { portrait: alternate }, scoring: "original" },
    }),
  );
  expect(screen.getByText(/Render overrides.*portrait.*alternate\.png/)).toBeVisible();
  const review = screen.getByLabelText("Review before approval");
  fireEvent.click(within(review).getByText(/Review details/));
  await tick();
  expect(review).toHaveTextContent("Build inputs portrait: portrait.png");
  expect(review).toHaveTextContent("Render overrides portrait: alternate.png");
});

it("previews incremented seeds without losing integer precision", () => {
  setup(
    draftOf({
      controls: { randomness: [{ path: "/3/inputs/seed", policy: "increment", start: "9007199254740993" }] },
      execution: { count: 3, inputs: {}, scoring: "original" },
    }),
  );
  fireEvent.click(screen.getByText(/^Seeds\b/));
  expect(screen.getByText(/9007199254740993\D+9007199254740994\D+9007199254740995/)).toBeVisible();
});

const KEPT = { location: "external", path: "/keep.png" };
const OVERRIDE = { location: "project", path: "alternate.png" };
/** A captured candidate expecting images named portrait, backdrop (inherited) and mask, with its seed policy still pending. */
const slotted = (review: Json = {}, extra: Json = {}) =>
  imported(
    {
      controls: {
        images: { "12": "portrait", "20": "backdrop", "31": "mask" },
        randomness: [{ path: "/3/inputs/seed", policy: "fixed" }],
      },
      inputs: { backdrop: { location: "project", path: "inherited/backdrop.png" } },
      unresolved: [
        { field: "inputs.portrait", message: "Needs a file." },
        { field: "inputs.mask", message: "Needs a file." },
        { field: "controls.randomness.0.policy", message: "Choose a policy." },
      ],
      ...review,
    },
    {
      source: { kind: "candidate", handle: "h" },
      inputs: { keep: KEPT },
      controls: { randomness: [{ path: "/3/inputs/seed", policy: "fixed", start: "0" }], frozen: [] },
      execution: { count: 2, inputs: { portrait: OVERRIDE }, scoring: "original" },
      ...extra,
    },
  );
const slot = (name: string) => within(screen.getByRole("group", { name: `Image ${name}` }));
const slotUpload = (name: string, filename = "n.png") => {
  fireEvent.click(slot(name).getByRole("button", { name: "Upload file" }));
  const input = screen.getByRole("group", { name: `Image ${name}` }).querySelector('input[type="file"]');
  if (!input) throw new Error("The file input is missing.");
  fireEvent.change(input, { target: { files: [new File(["x"], filename)] } });
};
const savedInput = (draft: Json | undefined, name: string) => (draft?.inputs as Json | undefined)?.[name];

it("assigns unrelated filenames to named slots, keeping other inputs, overrides and the pending seed", async () => {
  vi.mocked(upload).mockResolvedValueOnce(stored("IMG_0042.png"));
  vi.mocked(projectUploads).mockResolvedValue([
    { name: "scan final (2).jpg", path: "uploads/2/scan final (2).jpg", id: "2", media_type: "image/jpeg", size: 9 },
  ]);
  const { saveDraft } = setup(slotted(), undefined, { state: inUse });
  expect(slot("backdrop").getByText("backdrop.png")).toBeVisible();
  expect(slot("backdrop").getByText("From capture")).toBeVisible();
  expect(slot("mask").getByText("node 31")).toBeVisible();

  slotUpload("portrait", "IMG_0042.png");
  await tick();
  fireEvent.click(slot("mask").getByRole("button", { name: "Project files" }));
  await tick();
  fireEvent.click(screen.getByRole("button", { name: /scan final \(2\)\.jpg/ }));
  await tick();
  await settleTimers();

  const saved = lastSaved(saveDraft);
  expect(saved?.inputs).toEqual({
    keep: KEPT,
    portrait: { location: "project", path: "comfy/input/IMG_0042.png" },
    mask: { location: "project", path: "uploads/2/scan final (2).jpg" },
  });
  expect(saved?.execution).toMatchObject({ inputs: { portrait: OVERRIDE } });
  expect(saved?.confirmed).toBeUndefined();
  const build = within(screen.getByRole("region", { name: "Build inputs" }));
  expect(build.queryByRole("textbox", { name: "Name of portrait" })).not.toBeInTheDocument();
  expect(build.getByRole("textbox", { name: "Name of keep" })).toBeInTheDocument();
  expect(approve()).toBeDisabled();

  fireEvent.mouseDown(screen.getByRole("combobox", { name: "Policy" }));
  fireEvent.click(screen.getByRole("option", { name: "fixed" }));
  expect(approve()).toBeEnabled();
});

it("drops an upload whose slot or project is gone and keeps the newest choice for a slot", async () => {
  const first = deferred();
  const { saveDraft, rerender } = setup(slotted(), undefined, { state: inUse });
  slotUpload("portrait");
  rerender(slotted(), { ...STATE, project: { path: "p2" } } as unknown as StudioState);
  await flush(async () => first(stored("moved.png")));
  await tick();

  rerender(slotted(), inUse);
  const second = deferred();
  slotUpload("mask");
  rerender(slotted({ controls: { images: { "12": "portrait" } }, unresolved: [] }, { revision: 2 }), inUse);
  await flush(async () => second(stored("gone.png")));
  await tick();
  await settleTimers();
  expect(saveDraft).not.toHaveBeenCalled();

  const older = deferred();
  const newer = deferred();
  slotUpload("portrait");
  slotUpload("portrait");
  await flush(async () => {
    newer(stored("new.png"));
    older(stored("old.png"));
  });
  await settleTimers();
  expect(savedInput(lastSaved(saveDraft), "portrait")).toMatchObject({ path: "comfy/input/new.png" });
});

it("clears a service objection to an input as soon as a file is assigned to it", async () => {
  vi.mocked(upload).mockResolvedValueOnce(stored("fixed.png"));
  const saveDraft = vi.fn(
    async (_tab: string, saved: Json): Promise<Ack> => ({ draft_id: String(saved.draft_id), revision: 2 }),
  );
  saveDraft.mockRejectedValueOnce(new StudioFailure([{ field: "inputs.portrait", message: "File not found." }]));
  setup(slotted(), saveDraft, { state: inUse });
  fireEvent.change(summary(), { target: { value: "x" } });
  await settleTimers();
  expect(slot("portrait").getByText("File not found.")).toBeVisible();

  slotUpload("portrait");
  await tick();
  expect(screen.queryByText("File not found.")).not.toBeInTheDocument();
  expect(slot("portrait").getByText("fixed.png")).toBeVisible();
});

it("jumps from an approval objection to the missing image's slot inside the Files panel", async () => {
  const review = { controls: { images: { "12": "portrait" } }, unresolved: [{ field: "inputs.portrait", message: "Needs a file." }] };
  setup(slotted(review), undefined, { state: inUse });
  fireEvent.click(screen.getByText(/^Files\b/));
  expect(slot("portrait").getByRole("button", { name: "Upload file" })).not.toBeVisible();
  fireEvent.click(screen.getByText(/Review details/));
  await tick();
  fireEvent.click(screen.getByRole("button", { name: "Go to field" }));
  const upload = slot("portrait").getByRole("button", { name: "Upload file" });
  expect(upload).toBeVisible();
  expect(upload).toHaveFocus();
});

it("moves an unused input to a binding, reuses a bound photo and can clear one assignment", async () => {
  const { saveDraft } = setup(slotted(), undefined, { state: inUse });
  const use = (name: string, key: string) => {
    fireEvent.mouseDown(slot(name).getByRole("combobox", { name: "Use build input" }));
    fireEvent.click(screen.getByRole("option", { name: key }));
  };
  use("portrait", "keep");
  await tick();
  use("mask", "portrait");
  await tick();
  await settleTimers();
  expect(lastSaved(saveDraft)?.inputs).toEqual({ portrait: KEPT, mask: KEPT });
  fireEvent.click(slot("mask").getByRole("button", { name: "Clear" }));
  await settleTimers();
  expect(lastSaved(saveDraft)?.inputs).toEqual({ portrait: KEPT });
  expect(slot("mask").getByText("Needs a file.")).toBeVisible();
});

it("keeps a newer Studio assignment when a pending upload finishes", async () => {
  const delayed = deferred();
  const { saveDraft, rerender } = setup(slotted(), undefined, { state: inUse });
  slotUpload("portrait");
  await tick();
  rerender(slotted({}, { revision: 2, inputs: { portrait: KEPT } }), inUse);
  await flush(async () => delayed(stored("late.png")));
  await settleTimers();
  expect(saveDraft).not.toHaveBeenCalled();
  expect(slot("portrait").getByText("keep.png")).toBeVisible();
});


it("imports an external image only into the chosen binding and preserves the execution override", async () => {
  const finish = deferred();
  const draft = { ...uploadDraft(), source: { kind:"instruction", instruction:"Use sky" } };
  const { saveDraft } = setup(draft, undefined, { state: inUse });
  expect(approve()).toBeEnabled();
  const section = screen.getByRole("region", { name: "Build inputs" });
  const label = within(section).getByRole("button", { name: "Choose file to import" });
  const picker = label.querySelector('input[type="file"]');
  if (!picker) throw new Error("Missing external image picker");
  fireEvent.change(picker, { target: { files: [new File(["image"], "sky.png")] } });
  expect(approve()).toBeDisabled();
  await flush(async () => finish(stored("sky.png")));
  expect(approve()).toBeEnabled();
  await settleTimers();
  expect(lastSaved(saveDraft)).toMatchObject({
    inputs: { a: { location: "project", path: "comfy/input/sky.png" } },
    execution: { inputs: { b: [{ path: "/y" }] } },
  });
});

it("keeps inherited clip bindings singular and replaces the render override independently on exact edits", async () => {
  const build = {location:"project", path:"comfy/input/source.mp4"};
  const previous = {location:"project", path:"comfy/input/old.mp4"};
  const picture: Picture = {
    kind:"output", path:"comfy/output/new.mp4", media_type:"video/mp4", label:"New clip", facts:{kind:"video",media_type:"video/mp4",has_audio:false}, change:"c1", run:"r1",
  };
  const { saveDraft } = setup(draftOf({
    source:{kind:"edits", edits:[]},
    inputs:{clip:build},
    controls:{slots:[{node:"7", widget:"file", binding:"clip", kind:"video"}]},
    execution:{inputs:{clip:previous}, count:1, scoring:"original"},
  }), undefined, {state:inUse, picture});
  fireEvent.click(screen.getByRole("button", {name:/^Select New clip/}));
  expect(screen.getByRole("group", {name:"Movie clip"})).toHaveTextContent("source.mp4");
  const override = within(screen.getByRole("group", {name:"Override Movie clip"}));
  fireEvent.mouseDown(override.getByRole("combobox", {name:"Use as input"}));
  fireEvent.click(screen.getByRole("option", {name:"New clip"}));
  await settleTimers();
  const saved = lastSaved(saveDraft);
  expect(saved?.inputs).toEqual({clip:build});
  expect(saved?.execution).toMatchObject({inputs:{clip:{location:"project", path:picture.path}}});
});

it("shows inherited movie saves even with no file loader", () => {
  setup(draftOf({source:{kind:"edits", edits:[]}, controls:{slots:[], savers:[{node:"8", kind:"video", minimum:1}]}}));
  expect(screen.getByText(/node 8\b.*movie.*at least 1\b/)).toBeInTheDocument();
});

it("shows one draw for an exact workflow without seeds even when the draft requested four", () => {
  setup(draftOf({source:{kind:"edits", edits:[]}, controls:{randomness:[], slots:[], savers:[{node:"8",kind:"video",minimum:1}]},
    execution:{count:4, inputs:{}, scoring:"original"}}));
  expect(screen.getByRole("button", {name:"Approve & run 1 sample"})).toBeVisible();
});

const pairDraft = () => draftOf({
  source: { kind: "instruction", instruction: "Keep the composition" },
  inputs: { source: KEPT, portrait: { path: "face.png", location: "project" } },
  controls: { slots: ["source", "portrait"].map((binding, i) => ({ binding, node: String(i), widget: "image", kind: "image" })) },
  execution: { inputs: { source: OVERRIDE, portrait: OVERRIDE }, count: 2, scoring: "none" },
});

it("releases approval when a pending upload is superseded and ignores its late result", async () => {
  const late = deferred();
  const finish = deferred();
  const { act } = setup(pairDraft(), undefined, { state: inUse });
  slotUpload("portrait");
  slotUpload("portrait");
  expect(approve()).toBeDisabled();
  await flush(async () => finish(stored("replacement.png")));
  expect(approve()).toBeEnabled();
  await flush(async () => late(stored("abandoned.png")));
  fireEvent.click(approve());
  await tick();
  expect(act).toHaveBeenCalledWith("submit", { tab: "t1", draft: expect.objectContaining({
    inputs: { source: KEPT, portrait: { location: "project", path: "comfy/input/replacement.png" } },
  }) });
});

function reuseBuildSource() {
  const target = within(screen.getByRole("group", { name: "Override Image portrait" }));
  fireEvent.mouseDown(target.getByRole("combobox", { name: "Use build input" }));
  fireEvent.click(screen.getByRole("option", { name: "source" }));
}

it("submits the chosen construction file for just one override and restores its build binding on clear", async () => {
  const { act, saveDraft } = setup(pairDraft(), undefined, { state: inUse });
  let finish!: () => void;
  vi.mocked(inspectMedia).mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve({ kind: "image", media_type: "image/png" });
  }));
  reuseBuildSource();
  fireEvent.change(summary(), { target: { value: "Edited while checking the file" } });
  await settleTimers();
  expect(approve()).toBeDisabled();
  fireEvent.click(approve());
  await tick();
  expect(act).not.toHaveBeenCalled();
  await flush(async () => finish());
  await settleTimers();
  expect(act).not.toHaveBeenCalled();
  fireEvent.click(approve());
  await tick();
  expect(act).toHaveBeenCalledWith("submit", { tab: "t1", draft: expect.objectContaining({
    inputs: pairDraft().inputs,
    execution: { count: 2, inputs: { source: OVERRIDE, portrait: KEPT }, scoring: "none" },
  }) });
  const target = within(screen.getByRole("group", { name: "Override Image portrait" }));
  fireEvent.click(target.getByRole("button", { name: "Clear override" }));
  await settleTimers();
  expect(lastSaved(saveDraft)?.execution).toEqual({ count: 2, inputs: { source: OVERRIDE }, scoring: "none" });
  expect(lastSaved(saveDraft)?.inputs).toEqual(pairDraft().inputs);
});

it("ignores an inspected file after its build binding changes during assignment", async () => {
  let finish!: () => void;
  vi.mocked(inspectMedia).mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve({ kind: "image", media_type: "image/png" });
  }));
  const { saveDraft } = setup(pairDraft(), undefined, { state: inUse });
  reuseBuildSource();
  await tick();
  fireEvent.click(within(screen.getByRole("group", { name: "Image source" })).getByRole("button", { name: "Clear" }));
  await flush(async () => finish());
  await settleTimers();
  expect(lastSaved(saveDraft)?.execution).toEqual(pairDraft().execution);
  expect(lastSaved(saveDraft)?.inputs).not.toHaveProperty("source");
});

it.each([1, 4])("approves %i samples independently of a cleared selection with an explicitly bound file", async count => {
  const picture: Picture = { kind:"output", change:"c", run:"r", path:"out/sky.png", label:"Sky", media_type:"image/png" };
  const inputs = { sky: { location:"project", path:picture.path } };
  const controls = {
    slots: [{ node:"1", kind:"image", binding:"sky", widget:"image" }],
    savers: [{ node:"7", kind:"video", minimum:1 }, { node:"9", kind:"image", minimum:2 }],
  };
  const { act } = setup(draftOf({
    source: { kind:"instruction", instruction:"Make a still" },
    inputs, controls, execution:{ count:1, inputs:{}, scoring:"none" },
  }), undefined, { state:inUse, picture });
  fireEvent.click(screen.getByRole("button", { name:/^Select Sky/ }));
  fireEvent.change(screen.getByRole("spinbutton", {name:"Samples"}), { target:{ value:String(count) } });
  fireEvent.click(screen.getByRole("button", { name:"Clear tray" }));
  const outputs = screen.getByLabelText("Expected outputs per sample");
  expect(outputs).toHaveTextContent(/still/i);
  expect(outputs).toHaveTextContent(/video/i);
  expect(screen.getByLabelText("Render sources")).toHaveTextContent("sky.png");
  fireEvent.click(approve());
  await settleTimers();
  expect(act).toHaveBeenCalledExactlyOnceWith("submit", { tab:"t1", draft:expect.objectContaining({
    inputs, controls, execution:{ count, inputs:{}, scoring:"none" },
  }) });
});

it("does not infer an output from an instruction on an unknown graph", async () => {
  const draft = draftOf({
    source: { kind:"instruction", instruction:"Make a still" },
    inputs: { inspiration: KEPT, guide: { location: "project", path: "guide.png" } },
    execution: { count:2, inputs:{ inspiration: OVERRIDE }, scoring:"none" },
  });
  const { act } = setup(draft);
  const outputs = screen.getByLabelText("Expected outputs per sample");
  expect(outputs).not.toHaveTextContent(/still|video/i);
  const sources = screen.getByLabelText("Render sources");
  expect(sources).not.toHaveTextContent(/keep\.png|alternate\.png|guide\.png/);
  fireEvent.click(approve());
  await tick();
  expect(act).toHaveBeenCalledExactlyOnceWith("submit", { tab:"t1", draft });
});

it.each([true, false])("approves only the explicitly assigned output after a refusal (override %s)", async override => {
  const overrides = override ? { backdrop: OVERRIDE } : {};
  const picture: Picture = {kind:"output", change:"c1", run:"r1", label:"Stage", path:"comfy/output/stage.png",
    media_type:"image/png", facts:{kind:"image", media_type:"image/png"}};
  const { act, saveDraft } = setup(draftOf({
    source:{kind:"instruction",instruction:"Use this backdrop"}, inputs:{backdrop:KEPT},
    controls:{slots:[{node:"7",widget:"image",binding:"backdrop",kind:"image"}]},
    execution:{count:1,inputs:overrides,scoring:"none"},
  }), undefined, {state:inUse,picture});
  vi.mocked(upload).mockRejectedValueOnce(new Error("Unsupported media"));
  slotUpload("backdrop");
  await tick();
  fireEvent.click(screen.getByRole("button",{name:/^Select Stage/}));
  await settleTimers();
  const warning = screen.getByRole("alert");
  expect(warning).toHaveTextContent(KEPT.path);
  if (override) expect(warning).toHaveTextContent(OVERRIDE.path);
  expect(act).toHaveBeenCalledWith("input_notice",expect.objectContaining({name:"backdrop",failed:true,override:false}));
  expect(saveDraft).not.toHaveBeenCalled();
  fireEvent.mouseDown(slot("backdrop").getByRole("combobox",{name:"Use as input"}));
  fireEvent.click(screen.getByRole("option",{name:"Stage"}));
  expect(screen.queryByText(/Unsupported media/)).toBeNull();
  fireEvent.click(approve());
  await settleTimers();
  expect(act).toHaveBeenCalledWith("submit", {tab:"t1", draft:expect.objectContaining({
    inputs:{backdrop:{location:"project",path:picture.path}},
    execution:expect.objectContaining({inputs:overrides}),
  })});
});

it("allows an operator to withdraw a refused Studio assignment without approving anything", async () => {
  const { act } = setup(draftOf({inputs:{sky:KEPT}}), undefined, {failed:["sky"]});
  const notice = screen.getByRole("alert");
  expect(notice).toHaveTextContent(KEPT.path);
  fireEvent.click(within(notice).getByRole("button",{name:"Dismiss"}));
  await tick();
  expect(act).toHaveBeenCalledExactlyOnceWith("input_notice",{tab:"t1",draft_id:"d1",revision:1,name:"sky",override:false,failed:false});
});

it("clears a failed replacement when the operator explicitly reselects the same output", async () => {
  const picture: Picture = {kind:"output", change:"c1", run:"r1", label:"Sky", path:"comfy/output/sky.png",
    media_type:"image/png", facts:{kind:"image", media_type:"image/png"}};
  const { act } = setup(draftOf({
    inputs:{sky:{location:"project",path:picture.path}},
    controls:{slots:[{node:"7",widget:"image",binding:"sky",kind:"image"}]},
  }), undefined, {state:inUse,picture,failed:["sky"]});
  fireEvent.click(screen.getByRole("button",{name:/^Select Sky/}));
  fireEvent.mouseDown(slot("sky").getByRole("combobox",{name:"Use as input"}));
  fireEvent.click(screen.getByRole("option",{name:"Sky"}));
  await tick();
  expect(act).toHaveBeenCalledExactlyOnceWith("input_notice",{tab:"t1",draft_id:"d1",revision:1,name:"sky",override:false,failed:false});
});

it("reconfirms an override through the build picker even if its path is unchanged", async () => {
  const draft = { ...pairDraft(), execution: { inputs: { portrait: KEPT }, count: 2, scoring: "none" } };
  const { act } = setup(draft, undefined, { state: inUse, failedOverrides: ["portrait"] });
  reuseBuildSource();
  await tick();
  expect(act).toHaveBeenCalledWith("input_notice", expect.objectContaining({
    tab: "t1", name: "portrait", override: true, failed: false,
  }));
});
