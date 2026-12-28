import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, vi } from "vitest";
import { FakeStream, historyPage, iteration, renderStudio, workspaceRoutes } from "./testSupport";

const names = () => screen.getAllByRole("article").map((article) => article.getAttribute("aria-label"));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("older cards load by next_page, newest first, below the cards already shown, and an item a later page repeats is shown once", async () => {
  const asked: (string | null)[] = [];
  const pages: Record<string, ReturnType<typeof historyPage>> = {
    "1": historyPage([iteration("i6"), iteration("i5")], 2),
    "2": historyPage([iteration("i5"), iteration("i4"), iteration("i3")], 3),
    "3": historyPage([iteration("i2"), iteration("i1")], null),
  };
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/history": (request) => {
        const page = new URL(request.url).searchParams.get("page");
        asked.push(page);
        return pages[page ?? "1"];
      },
    }),
  );

  await screen.findByRole("article", { name: "Change i6" });
  expect(names()).toEqual(["Change i6", "Change i5"]);
  await userEvent.click(screen.getByRole("button", { name: "Show older" }));
  await screen.findByRole("article", { name: "Change i3" });
  expect(names()).toEqual(["Change i6", "Change i5", "Change i4", "Change i3"]);
  await userEvent.click(screen.getByRole("button", { name: "Show older" }));

  await screen.findByRole("article", { name: "Change i1" });
  expect(names()).toEqual(["Change i6", "Change i5", "Change i4", "Change i3", "Change i2", "Change i1"]);
  expect(asked).toEqual(["1", "2", "3"]);
  expect(screen.queryByRole("button", { name: "Show older" })).toBeNull();
});

/** A history of `ids`, newest first, two to a page, as Optimus pages it. */
const paged = (ids: () => string[]) => (request: Request) => {
  const page = Number(new URL(request.url).searchParams.get("page") ?? "1");
  const all = ids();
  const items = all.slice((page - 1) * 2, page * 2).map((id) => iteration(id));
  return { branch: "main", page, next_page: page * 2 < all.length ? page + 1 : null, items };
};

test("new activity that shifts the page boundaries leaves every card the reader had loaded, each once, in order", async () => {
  let ids = ["i4", "i3", "i2", "i1"];
  const stream = new FakeStream();
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": paged(() => ids) }), { stream });
  await screen.findByRole("article", { name: "Change i4" });
  await userEvent.click(screen.getByRole("button", { name: "Show older" }));
  await screen.findByRole("article", { name: "Change i1" });

  ids = ["i5", ...ids];
  await act(async () => stream.emit("branches"));

  await screen.findByRole("article", { name: "Change i5" });
  expect(names()).toEqual(["Change i5", "Change i4", "Change i3", "Change i2", "Change i1"]);
});

/** The card list's scroll view: the nearest ancestor of a card that scrolls. */
function scrollViewOf(card: HTMLElement): HTMLElement {
  for (let view = card.parentElement; view; view = view.parentElement) if (getComputedStyle(view).overflowY === "auto") return view;
  throw new Error("The cards have no scroll view.");
}

/**
 * jsdom has no layout, so the card list's scroll view gets one: every card is 120px tall and stacked in document
 * order, the view is 400px tall, and `scrollHeight` and each card's top follow from the cards present. An
 * implementation passes by keeping the card the reader was on at the same place in the view, whichever way it measures.
 */
function layOut(scroller: HTMLElement, extraHeight = 0) {
  const cards = () => [...scroller.querySelectorAll<Element>("article")];
  vi.spyOn(scroller, "scrollHeight", "get").mockImplementation(() => cards().length * 120);
  vi.spyOn(scroller, "clientHeight", "get").mockReturnValue(400);
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(120);
  const place = (card: Element) => {
    const top = cards().indexOf(card) * 120 + extraHeight - scroller.scrollTop;
    return { top, bottom: top + 120, left: 0, right: 900, width: 900, height: 120, x: 0, y: top, toJSON: () => ({}) };
  };
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    return this === scroller ? { top: 0, bottom: 400, left: 0, right: 900, width: 900, height: 400, x: 0, y: 0, toJSON: () => ({}) } : place(this);
  });
}

test("new activity arriving while the reader is part-way down the list leaves the card they are on where it was", async () => {
  const observers = new Map<Element, () => void>();
  vi.stubGlobal("ResizeObserver", class {
    callback: () => void;
    constructor(callback: () => void) { this.callback = callback; }
    observe(element: Element) { observers.set(element, this.callback); }
    disconnect() { observers.forEach((value, key) => { if (value === this.callback) observers.delete(key); }); }
  });
  let ids = ["i5", "i4", "i3", "i2", "i1"];
  const stream = new FakeStream();
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/history": () => ({ branch: "main", page: 1, next_page: null, items: ids.map((id) => iteration(id)) }) }), { stream });
  const reading = await screen.findByRole("article", { name: "Change i3" });
  const scroller = scrollViewOf(reading);
  layOut(scroller);
  scroller.scrollTop = 240;
  act(() => void scroller.dispatchEvent(new Event("scroll")));
  const before = reading.getBoundingClientRect().top;

  ids = ["i6", ...ids];
  await act(async () => stream.emit("branches"));

  await screen.findByRole("article", { name: "Change i6" });
  expect(names()).toEqual(["Change i6", "Change i5", "Change i4", "Change i3", "Change i2", "Change i1"]);
  expect(screen.getByRole("article", { name: "Change i3" }).getBoundingClientRect().top).toBe(before);

  // The new card's image loads after the initial insertion.
  layOut(scroller, 300);
  act(() => observers.forEach((resize, element) => { if (element.contains(reading)) resize(); }));
  expect(reading.getBoundingClientRect().top).toBe(before);
});
