import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { PictureDrawer, PictureProvider, PictureTile } from "./Pictures";
import type { Picture } from "./pictureData";

afterEach(() => { cleanup(); vi.useRealTimers(); });

const gallery: Picture[] = [1, 2, 3, 4, 5].map((n) => ({
  path: `out/${n}.png`, label: `Image ${n}`, change: "c1", run: `r${n}`, sample: "s1", seed: String(n), inputs: { cfg: n > 2 ? "8" : "7" },
}));
const Tiles = () => <PictureProvider>{gallery.map((p) => <PictureTile key={p.path} picture={p} gallery={gallery} />)}<PictureDrawer /></PictureProvider>;
const tile = (n: number) => screen.getByRole("button", { name: new RegExp("^Select Image " + n) });

it("selects in order, refuses a fifth with an explanation and removes individually", () => {
  render(<Tiles />);
  expect(screen.queryByRole("region", { name: "Selected pictures" })).toBeNull();
  [3, 1, 2, 4, 5].forEach((n) => fireEvent.click(tile(n)));
  const drawer = screen.getByRole("region", { name: "Selected pictures" });
  expect(within(drawer).getAllByRole("listitem").map((li) => li.textContent?.slice(0,1))).toEqual(["1", "2", "3", "4"]);
  expect(within(drawer).getByText(/Four files is the limit/)).toBeInTheDocument();
  expect(tile(5)).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(within(drawer).getByRole("button", { name: /^Remove Image 1/ }));
  expect(within(drawer).getByText("3 of 4 selected")).toBeInTheDocument();
  fireEvent.click(within(drawer).getByRole("button", { name: "Clear" }));
  expect(screen.queryByRole("region", { name: "Selected pictures" })).toBeNull();
});

it("previews after the delay without selecting and dismisses on Escape", () => {
  vi.useFakeTimers();
  render(<Tiles />);
  fireEvent.mouseEnter(tile(1));
  act(() => { vi.advanceTimersByTime(250); });
  expect(screen.queryByRole("tooltip")).toBeNull();
  act(() => { vi.advanceTimersByTime(60); });
  expect(screen.getByRole("tooltip")).toBeInTheDocument();
  expect(tile(1)).toHaveAttribute("aria-pressed", "false");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).toBeNull();
  fireEvent.keyDown(tile(2), { key: "p" });
  expect(screen.getByRole("tooltip")).toBeInTheDocument();
});

it("names a missing file and leaves it and the other selections usable", () => {
  render(<Tiles />);
  fireEvent.error(tile(1).querySelector("img")!);
  expect(within(tile(1)).getByText("Missing")).toBeInTheDocument();
  fireEvent.click(tile(1));
  fireEvent.click(tile(2));
  expect(screen.getByText("2 of 4 selected")).toBeInTheDocument();
});

it("views along the gallery without selecting and keeps the drawer after closing", () => {
  render(<Tiles />);
  fireEvent.click(tile(5));
  fireEvent.click(screen.getByRole("button", { name: /^View Image 2/ }));
  const viewer = screen.getByRole("dialog");
  expect(within(viewer).getByText(/2 of 5/)).toBeInTheDocument();
  expect(within(viewer).getByRole("button",{name:"Select"})).toHaveAttribute("aria-pressed", "false");
  fireEvent.keyDown(viewer, { key: "ArrowRight" });
  expect(within(viewer).getByText(/3 of 5/)).toBeInTheDocument();
  expect(within(viewer).getByRole("link", { name: "Save original of Image 3" })).toHaveAttribute("href", "/api/file?path=out%2F3.png");
  fireEvent.click(within(viewer).getByRole("button", { name: "Select" }));
  expect(screen.getByText("2 of 4 selected")).toBeInTheDocument();
  fireEvent.click(within(viewer).getByRole("button", { name: "Close view" }));
  expect(screen.getByText("2 of 4 selected")).toBeInTheDocument();
});

it("compares the selection with only the inputs that differ", () => {
  render(<Tiles />);
  expect(screen.queryByRole("button", { name: "Compare" })).toBeNull();
  [1, 3].forEach((n) => fireEvent.click(tile(n)));
  fireEvent.click(screen.getByRole("button", { name: "Compare" }));
  const compare = screen.getByRole("dialog");
  expect(within(compare).getByRole("region", { name: "Image 1" })).toHaveTextContent("cfg: 7");
  expect(within(compare).getByRole("region", { name: "Image 3" })).toHaveTextContent("cfg: 8");
  expect(within(compare).getByRole("switch", { name: "Linked zoom and pan" })).toBeDisabled();
});
