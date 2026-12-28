import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { exploration, fileUrl, historyPage, iteration, renderStudio, workspaceRoutes } from "./testSupport";

const showing = (...items: Record<string, unknown>[]) => renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": () => historyPage(items) }));
const card = async (name: string | RegExp) => within(await screen.findByRole("article", { name }));

/** The workflow bytes as the file route serves them, including bytes that are not valid text. */
const WRITTEN = new Uint8Array([123, 34, 110, 34, 58, 34, 0xc3, 0xa9, 0xff, 34, 125, 13, 10]);

let saved: { name: string; content: Uint8Array }[];
let asked: string[];
let answer: () => Response;

beforeEach(() => {
  saved = [];
  asked = [];
  answer = () => new Response(WRITTEN, { status: 200, headers: { "content-type": "application/json", "content-disposition": "attachment" } });
  const blobs = new Map<string, Blob>();
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://studio.test"));
    asked.push(request.url.replace("http://studio.test", ""));
    return answer();
  });
  URL.createObjectURL = (blob: Blob) => (blobs.set(`blob:${blobs.size}`, blob), `blob:${blobs.size - 1}`);
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    const blob = blobs.get(this.href.replace(/^.*(blob:\d+)$/, "$1"));
    void blob?.arrayBuffer().then((buffer) => saved.push({ name: this.download, content: new Uint8Array(buffer) }));
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const missing = () => new Response(JSON.stringify({ error: { kind: "output_not_found", message: "The file is not one this item names." } }), { status: 404 });
const unreadable = () => new Response(JSON.stringify({ error: { kind: "output_unreadable", message: "The file could not be read: Permission denied." } }), { status: 500 });

test("a card with an artifact offers a workflow download in every state, and a card without one offers nothing", async () => {
  showing(
    iteration("i4", { state: "running", phase: "executing", ended_at: null, actions: ["stop"] }),
    iteration("i3", { state: "failed", error: "Out of memory", actions: [] }),
    iteration("i2", { state: "stopped", error: "Stopped by the operator", actions: [] }),
    iteration("i1"),
    iteration("i0", { artifact: null }),
  );

  for (const id of ["i4", "i3", "i2", "i1"]) expect((await card(`Change ${id}`)).getByRole("button", { name: /download/i })).toBeVisible();

  expect((await card("Change i0")).queryByRole("button", { name: /download/i })).toBeNull();
  expect((await card("Change i1")).getByText("Workflow: /projects/portrait/artifacts/i1/workflow.json")).toBeVisible();
});

test("a try inside an exploration offers the download too", async () => {
  showing(exploration("x1", [iteration("t1")]));

  const article = await card("Change t1");

  expect(article.getByRole("button", { name: /download/i })).toBeVisible();
});

test("the download asks the file route for the artifact and saves its bytes unchanged under a name from the branch and iteration", async () => {
  showing(iteration("i2", { branch: "feature/lighthouse" }));

  fireEvent.click((await card("Change i2")).getByRole("button", { name: /download/i }));

  await waitFor(() => expect(saved).toHaveLength(1));
  expect(asked).toEqual([fileUrl("i2", "/projects/portrait/artifacts/i2/workflow.json")]);
  expect(saved[0]!.content).toEqual(WRITTEN);
  expect(saved[0]!.name).toBe("featurelighthouse-i2.json");
});

test("characters unsafe in a file name are removed from the saved name", async () => {
  showing(iteration("i7", { branch: "../release/v1.2:*? x" }));

  fireEvent.click((await card("Change i7")).getByRole("button", { name: /download/i }));

  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0]!.name).toBe("releasev1.2x-i7.json");
});

test.each([
  ["missing, or not a file such as a directory", missing, /missing|not a file/i],
  ["unreadable", unreadable, /Permission denied/],
] as const)("a %s workflow file shows its reason beside the control, saves nothing and leaves the rest of the card", async (_, route, reason) => {
  answer = route;
  showing(iteration("i2"));
  const article = await card("Change i2");

  fireEvent.click(article.getByRole("button", { name: /download/i }));

  expect(await article.findByText(reason)).toBeVisible();
  expect(saved).toEqual([]);
  expect(article.getByRole("button", { name: /download/i })).toBeEnabled();
  expect(article.getByText("Workflow: /projects/portrait/artifacts/i2/workflow.json")).toBeVisible();
  expect(article.getByText("State: finished")).toBeVisible();
  expect(article.getByText("Lesson: Lesson of i2")).toBeVisible();
  expect(article.queryByText(/no workflow|not recorded/i)).toBeNull();
});

test("the hint says only how to open the file, and the control's title carries the caveat", async () => {
  showing(iteration("i2"));
  const article = await card("Change i2");

  expect(article.getByText(/open it in ComfyUI or drop it on its page/i)).toBeVisible();
  expect(article.queryByText(/reproduce|exact|identical/i)).toBeNull();
  const title = article.getByRole("button", { name: /download/i }).getAttribute("title") ?? "";
  expect(title).toMatch(/seeds/i);
  expect(title).toMatch(/node packs/i);
  expect(title).toMatch(/models/i);
});

test("before the control is used the card asks for nothing and writes nothing", async () => {
  showing(iteration("i2"));

  await card("Change i2");

  expect(asked).toEqual([]);
  expect(saved).toEqual([]);
});
