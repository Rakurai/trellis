import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act as flush, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DraftEditor, SAVE_DELAY } from "./DraftEditor";
import { stringifyExact } from "./numbers";
import type { Json, StudioState, Tab } from "./studio";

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

const setup = (draft: Json, saveDraft = vi.fn(async (_tab: string, saved: Json): Promise<Ack> => ({ draft_id: String(saved.draft_id), revision: Number(saved.revision) + 1 }))) => {
  const act = vi.fn(async () => {});
  const view = (next: Json) => <DraftEditor state={STATE} act={act} busy={false} saveDraft={saveDraft} tab={tabOf(next)} />;
  const rendered = render(view(draft));
  return { act, saveDraft, rerender: (next: Json) => rendered.rerender(view(next)) };
};

const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
const settleTimers = () => flush(async () => void (await vi.advanceTimersByTimeAsync(SAVE_DELAY)));
const tick = () => flush(async () => void (await vi.advanceTimersByTimeAsync(0)));
const approve = () => screen.getByRole("button", { name: /Approve/ });
const summary = () => screen.getByRole("textbox", { name: "Summary" });

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

it("keeps typing unsaved when a save is refused and does not approve it", async () => {
  const refusal = Object.assign(new Error("refused"), { fields: [{ field: "summary", message: "Too long" }] });
  const saveDraft = vi.fn(async (): Promise<Ack> => Promise.reject(refusal));
  const { act } = setup(draftOf(), saveDraft);
  const u = user();
  await u.type(summary(), "x");
  await settleTimers();
  expect(screen.getByRole("status")).toHaveTextContent("Not saved");
  expect(summary()).toHaveValue("x");
  expect(screen.getAllByText("Too long")).toHaveLength(1);
  await u.click(approve());
  await tick();
  expect(saveDraft).toHaveBeenCalledTimes(2);
  expect(act).not.toHaveBeenCalled();
});

it("approves the complete visible draft only after every delayed save is acknowledged", async () => {
  const { calls, saveDraft } = pendingSaves();
  const { act } = setup(draftOf(), saveDraft);
  const u = user();
  await u.type(summary(), "a");
  await settleTimers();
  await u.type(summary(), "b");
  await settleTimers();
  expect(saveDraft).toHaveBeenCalledTimes(1);
  await u.click(approve());
  await tick();
  expect(act).not.toHaveBeenCalled();

  await flush(async () => calls[0].settle({ draft_id: "d1", revision: 2 }));
  await tick();
  expect(saveDraft).toHaveBeenCalledTimes(2);
  expect(calls[1].draft).toMatchObject({ summary: "ab", revision: 2 });
  expect(act).not.toHaveBeenCalled();

  await flush(async () => calls[1].settle({ draft_id: "d1", revision: 3 }));
  await tick();
  expect(act).toHaveBeenCalledWith("submit", { tab: "t1", draft: expect.objectContaining({ draft_id: "d1", revision: 3, summary: "ab" }) });
});

it("ignores an older refresh, adopts a newer one and starts over on a replacement draft", async () => {
  const { rerender } = setup(draftOf({ summary: "mine" }));
  const u = user();
  await u.type(summary(), "!");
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
  const u = user();
  const start = screen.getByRole("textbox", { name: "Start" });
  await u.clear(start);
  await u.type(start, "9007199254740993");
  await settleTimers();
  expect(saveDraft).toHaveBeenCalledTimes(1);
  expect(saveDraft.mock.calls[0][1]).toMatchObject({ controls: { randomness: [{ path: "/seed", start: "9007199254740993" }] } });

  await u.clear(start);
  await u.type(start, "18446744073709551616");
  expect(start).toHaveValue("1844674407370955161");
  expect(screen.getByText(/from 0 to 18446744073709551615/)).toBeInTheDocument();
});

it("keeps large integers in a typed patch exact", async () => {
  const { saveDraft } = setup(draftOf({ source: { kind: "edits", edits: [] } }));
  const u = user();
  await u.click(screen.getByRole("textbox", { name: "JSON Patch" }));
  await u.paste('[{"op":"replace","path":"/1/seed","value":9007199254740993}]');
  await settleTimers();
  const edits = saveDraft.mock.calls[0][1].source.edits;
  expect(stringifyExact(edits)).toContain("9007199254740993");
});

const imported = (review: Json, extra: Json = {}) =>
  draftOf({ source: { kind: "import", handle: "h" }, prepare_source: { path: "/w.json" }, review: { handle: "h", unresolved: [], controls: {}, ...review }, ...extra });

it("blocks approval while a review blocker stands and allows it once none remain", () => {
  setup(imported({ unresolved: [{ field: "inputs.image", message: "Needs a file." }] }));
  expect(approve()).toBeDisabled();
});

it("allows approval of a review with no blockers", () => {
  setup(imported({}));
  expect(approve()).toBeEnabled();
});

it("holds approval until the operator picks a policy, even the one proposed", async () => {
  const proposed = [{ path: "/seed", policy: "fixed" }];
  const chosen = [{ path: "/seed", policy: "fixed", start: "0" }];
  setup(imported({ controls: { randomness: proposed }, unresolved: [{ field: "controls.randomness.0.policy", message: "Choose a policy." }] }, { controls: { randomness: chosen, frozen: [] } }));
  expect(approve()).toBeDisabled();
  const u = user();
  await u.click(screen.getByRole("combobox", { name: "Policy" }));
  await u.click(screen.getByRole("option", { name: "fixed" }));
  expect(approve()).toBeEnabled();
});
