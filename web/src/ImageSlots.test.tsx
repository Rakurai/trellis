import { renderProject as render } from "./renderProject";
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ImageSlots, MediaSavers, mediaSlots } from "./ImageSlots";
import type { Picture } from "./pictureData";
import { type Schema, inspectMedia, upload } from "./studio";

const pictures = vi.hoisted(() => ({ selected: [] as Picture[] }));

vi.mock("./MediaView", () => ({ MediaPreview: ({ label }: { label: string }) => <span>{label}</span> }));
vi.mock("./Pictures", () => ({ usePictures: () => ({ selected: pictures.selected }) }));
vi.mock("./studio", async (original) => ({ ...(await original<typeof import("./studio")>()), upload: vi.fn(), inspectMedia: vi.fn() }));

afterEach(() => {
  cleanup();
  pictures.selected = [];
  vi.mocked(upload).mockReset();
});

const review = (controls: Schema["Controls"], unresolved: { field: string; message: string }[] = []) =>
  ({ controls: { randomness: [], ...controls }, unresolved });

const still: Picture = { kind: "output", change: "c", run: "r", path: "comfy/output/a.png", label: "a.png", media_type: "image/png" };
const movie: Picture = { kind: "output", change: "c", run: "r", path: "comfy/output/b.mp4", label: "b.mp4", media_type: "video/mp4", facts:{kind:"video",media_type:"video/mp4",has_audio:false} };
const preview: Picture = { kind: "preview", path: "previews/c.png", label: "c.png", workspace: "w" };

const mount = (slots: ReturnType<typeof mediaSlots>, onAssign = vi.fn()) => {
  render(<ImageSlots slots={slots} inputs={{}} captured={{}} project="/example" disabled={false} errors={[]} onAssign={onAssign} />);
  return onAssign;
};

it("declares typed slots beside the legacy image map without renaming existing image bindings", () => {
  const slots = mediaSlots(review(
    { images: { "1": "photo" }, slots: [{ node: "7", widget: "file", kind: "video", binding: "clip" }] },
    [{ field: "inputs.extra", message: "Needs a file." }],
  ));
  mount(slots);
  expect(screen.getByRole("group", { name: "Movie clip" })).toHaveTextContent(/node 7(?!\d)/);
  expect(screen.getByRole("group", { name: "Image photo" })).toHaveTextContent(/node 1(?!\d)/);
  expect(screen.getByRole("group", { name: "Image extra" })).toBeInTheDocument();
});

it("lists every expected saver with its kind and minimum, and nothing without declared savers", () => {
  const { unmount } = render(<MediaSavers review={review({ savers: [{ node: "9", kind: "video", minimum: 1 }, { node: "4", kind: "image", minimum: 2 }] })} />);
  expect(screen.getByText(/node 9\b.*movie.*at least 1\b/)).toBeInTheDocument();
  expect(screen.getByText(/node 4\b.*image.*at least 2\b/)).toBeInTheDocument();
  unmount();
  render(<MediaSavers review={review({})} />);
  expect(screen.queryByRole("region", { name: "Expected saves" })).toBeNull();
});

it("assigns a selected movie output by its existing path to a movie slot only, excluding stills and previews", () => {
  const sound: Picture = {...movie, path:"sound.mp4", label:"sound.mp4",
    facts:{kind:"video", media_type:"video/mp4", has_audio:true}};
  pictures.selected = [still, movie, preview, sound];
  const onAssign = mount([{ name: "clip", nodes: ["7"], kind: "video" }]);
  const slot = within(screen.getByRole("group", { name: "Movie clip" }));
  fireEvent.mouseDown(slot.getByLabelText("Use as input"));
  const options = screen.getAllByRole("option").map((option) => option.textContent);
  expect(options).toEqual(["b.mp4"]);
  fireEvent.click(screen.getByRole("option", { name: "b.mp4" }));
  expect(onAssign).toHaveBeenCalledWith("clip", "comfy/output/b.mp4", undefined);
});

it("offers nothing to assign before the operator selects a file", () => {
  mount([{ name: "clip", nodes: [], kind: "video" }]);
  expect(screen.queryByLabelText("Use as input")).toBeNull();
});

it("refuses an upload of the wrong kind and leaves the slot unassigned", async () => {
  vi.mocked(upload).mockResolvedValueOnce({ id: "1", name: "s.png", path: "inputs/s.png", media_type: "image/png", size: 1 });
  const onAssign = mount([{ name: "clip", nodes: [], kind: "video" }]);
  const group = screen.getByRole("group", { name: "Movie clip" });
  const input = group.querySelector('input[type="file"]');
  expect(input).toHaveAttribute("accept", "video/*");
  fireEvent.change(input!, { target: { files: [new File(["x"], "s.png")] } });
  expect(await screen.findByText(/needs a movie, not image\/png/)).toBeInTheDocument();
  await waitFor(() => expect(onAssign).not.toHaveBeenCalled());
});

it("does not assign an upload that completes after a newer draft revision takes the same slot", async () => {
  let finish!: (file: Schema["Upload"]) => void;
  vi.mocked(upload).mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  const onAssign = vi.fn();
  const view = (revision: number) => <ImageSlots slots={[{ name:"clip", kind:"video", nodes:["7"] }]}
    adoption={revision} project="/example" disabled={false} inputs={{}} captured={{}} errors={[]} onAssign={onAssign} />;
  const { container, rerender } = render(view(4));
  fireEvent.change(container.querySelector('input[type="file"]')!, { target: { files: [new File(["x"], "clip.mp4")] } });
  await waitFor(() => expect(upload).toHaveBeenCalled());
  rerender(view(5));
  await act(async () => finish({ name:"clip.mp4", id:"clip", path:"comfy/input/clip.mp4", size:1, media_type:"video/mp4" }));
  expect(onAssign).not.toHaveBeenCalled();
});

it("keeps an unused build movie in place when reassigned to a still slot", async () => {
  vi.mocked(inspectMedia).mockResolvedValueOnce({kind:"video", media_type:"video/mp4"});
  const onAssign = vi.fn();
  render(<ImageSlots slots={[{ name:"portrait", kind:"image", nodes:["2"] }]} project="/example" disabled={false}
    inputs={{ clip: { path:"comfy/input/wrong.jpg", location:"project" } }} captured={{}} errors={[]} onAssign={onAssign} />);
  fireEvent.mouseDown(screen.getByRole("combobox", { name:"Use build input" }));
  fireEvent.click(screen.getByRole("option", {name:"clip"}));
  expect(await screen.findByText("portrait needs an image.")).toBeVisible();
  expect(onAssign).not.toHaveBeenCalled();
});

it("keeps a sound movie out of a movie slot and explains the refusal", async () => {
  vi.mocked(upload).mockResolvedValueOnce({id:"1", name:"a.mp4", path:"inputs/a.mp4", media_type:"video/mp4", size:1,
    media:{kind:"video",media_type:"video/mp4",has_audio:true}});
  const onAssign = mount([{name:"clip", nodes:[], kind:"video"}]);
  const group = screen.getByRole("group",{name:"Movie clip"});
  fireEvent.change(group.querySelector('input[type="file"]')!, {target:{files:[new File(["x"],"a.mp4")]}});
  expect(await screen.findByText(/sound/i)).toBeInTheDocument();
  expect(onAssign).not.toHaveBeenCalled();
});

it("offers legacy movies only after verifying that they are silent", async () => {
  pictures.selected = [{...movie,facts:undefined},{...movie,path:"waves.mp4",label:"Waves",facts:undefined}];
  vi.mocked(inspectMedia).mockImplementation(async (_, path) => ({
    kind:"video",media_type:"video/mp4",has_audio:path === "waves.mp4",
  }));
  mount([{name:"clip",nodes:[],kind:"video"}]);
  fireEvent.mouseDown(await screen.findByLabelText("Use as input"));
  expect(screen.getByRole("option",{name:"b.mp4"})).toBeVisible();
  expect(screen.queryByRole("option",{name:"Waves"})).toBeNull();
});
