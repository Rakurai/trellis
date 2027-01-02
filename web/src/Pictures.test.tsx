import { renderProject as render } from "./renderProject";
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { PictureDrawer, PictureProvider, PictureTile } from "./Pictures";
import { PictureRow } from "./RunEvidence";
import { changePictures, type Picture } from "./pictureData";
import { ProjectFiles } from "./ProjectFiles";
import { MediaView } from "./MediaView";
import { projectUploads, inspectMedia, StudioFailure, type Act, type Change, type StudioState } from "./studio";

vi.mock("./studio", async (original) => ({ ...(await original<typeof import("./studio")>()), inspectMedia: vi.fn(), projectUploads: vi.fn() }));

afterEach(() => { cleanup(); vi.useRealTimers(); });

const gallery: Picture[] = [1, 2, 3, 4, 5].map((n) => ({
  kind: "output", path: `out/${n}.png`, label: `Image ${n}`, change: "c1", run: `r${n}`, sample: "s1", seed: String(n), inputs: { cfg: n > 2 ? "8" : "7", model: "shared.safetensors" },
}));
const Tiles = () => <PictureProvider>{gallery.map((p) => <PictureTile key={p.path} picture={p} gallery={gallery} />)}<PictureDrawer /></PictureProvider>;
const tile = (n: number) => screen.getByRole("button", { name: new RegExp("^Select Image " + n) });

it("selects in order, refuses a fifth with an explanation and removes individually", () => {
  render(<Tiles />);
  expect(screen.queryByRole("region", { name: "Selected pictures" })).toBeNull();
  [3, 1, 2, 4, 5].forEach((n) => fireEvent.click(tile(n)));
  const drawer = screen.getByRole("region", { name: "Selected pictures" });
  const order = () => within(drawer).getAllByRole("listitem").map(li =>
    within(li).getByRole("button", {name:/^Remove Image/}).getAttribute("aria-label")?.match(/Image \d+/)?.[0]);
  expect(order()).toEqual(["Image 3", "Image 1", "Image 2", "Image 4"]);
  expect(within(drawer).getByText(/Four files is the limit/)).toBeInTheDocument();
  expect(tile(5)).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(within(drawer).getByRole("button", { name: /^Remove Image 1/ }));
  expect(order()).toEqual(["Image 3", "Image 2", "Image 4"]);
  fireEvent.click(within(drawer).getByRole("button", { name: "Clear tray" }));
  expect(screen.queryByRole("region", { name: "Selected pictures" })).toBeNull();
});

it("previews after the delay without selecting and dismisses on Escape", () => {
  vi.useFakeTimers();
  render(<Tiles />);
  fireEvent.mouseEnter(tile(1));
  expect(screen.queryByRole("tooltip")).toBeNull();
  act(() => { vi.runOnlyPendingTimers(); });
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
  expect(within(viewer).getByRole("link", { name: "Save original of Image 3" })).toHaveAttribute("href", "/api/file?path=out%2F3.png&project=%2Fexample&download=true");
  fireEvent.click(within(viewer).getByRole("button", { name: "Select" }));
  expect(screen.getByText("2 of 4 selected")).toBeInTheDocument();
  expect(within(viewer).getByRole("button", { name: "Select" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(within(viewer).getByRole("button", { name: "Select" }));
  expect(screen.getByText("1 of 4 selected")).toBeInTheDocument();
  fireEvent.click(within(viewer).getByRole("button", { name: "Select" }));
  fireEvent.click(within(viewer).getByRole("button", { name: "Close view" }));
  expect(screen.getByText("2 of 4 selected")).toBeInTheDocument();
});

const studio = { tabs: [{ id: "t1" }], active: "t1" } as unknown as StudioState;
const managed: Picture = { ...gallery[0]!, sampleId: "smp1", outputId: "out1" };
const lockTile = (act: Act | undefined, picture: Picture = managed) =>
  render(<PictureProvider studio={studio} act={act}><PictureTile picture={picture} gallery={[picture]} /></PictureProvider>);
const lockButton = () => screen.queryByRole("button", { name: /^Lock settings of/ });

it("locks a managed sample onto the selected branch and offers a new branch only for work in progress", async () => {
  const act = vi.fn<Act>()
    .mockRejectedValueOnce(new StudioFailure([{ field: "branch", message: "This branch has work in progress: edit the draft first." }]))
    .mockResolvedValueOnce(undefined);
  lockTile(act);
  fireEvent.click(lockButton()!);
  const dialog = await screen.findByRole("dialog");
  expect(act).toHaveBeenLastCalledWith("lock_sample", { tab: "t1", change: "c1", sample: "smp1", output: "out1", branch: false });
  expect(within(dialog).getByRole("alert")).toHaveTextContent(/^This branch has work in progress/);
  fireEvent.click(within(dialog).getByRole("button", { name: "Open on new branch" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(act).toHaveBeenLastCalledWith("lock_sample", { tab: "t1", change: "c1", sample: "smp1", output: "out1", branch: true });
});

it("shows any other refusal without offering a branch, and Cancel leaves nothing started", async () => {
  const act = vi.fn<Act>().mockRejectedValue(new StudioFailure([{ field: "sample", message: "No recorded seed binding." }]));
  lockTile(act);
  fireEvent.click(lockButton()!);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByRole("alert")).toHaveTextContent("No recorded seed binding.");
  expect(within(dialog).queryByRole("button", { name: "Open on new branch" })).toBeNull();
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(act).toHaveBeenCalledTimes(1);
});

it("offers no lock without a managed sample, an action or a preview", () => {
  const { unmount } = lockTile(vi.fn<Act>(), gallery[0]);
  expect(lockButton()).toBeNull();
  unmount();
  lockTile(undefined);
  expect(lockButton()).toBeNull();
  cleanup();
  lockTile(vi.fn<Act>(), { kind: "preview", path: "w/p.png", label: "p.png", workspace: "w1" });
  expect(lockButton()).toBeNull();
});

it("retries only the unavailable thumbnail, keeping the selection and returning focus to the tile", () => {
  render(<Tiles />);
  fireEvent.click(tile(2));
  fireEvent.error(tile(1).querySelector("img")!);
  expect(screen.queryByRole("button", { name: /^Retry loading Image 2/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Retry loading Image 1/ }));
  expect(tile(1).querySelector("img")).not.toBeNull();
  expect(screen.queryByRole("button", { name: /^Retry loading/ })).toBeNull();
  expect(tile(1)).toHaveFocus();
  expect(tile(2)).toHaveAttribute("aria-pressed", "true");
});

it("compares in selection order and offers linked zoom only after matching stills load", () => {
  render(<Tiles />);
  expect(screen.queryByRole("button", { name: "Compare" })).toBeNull();
  [3, 1].forEach((n) => fireEvent.click(tile(n)));
  fireEvent.click(screen.getByRole("button", { name: "Compare" }));
  const compare = within(screen.getByRole("dialog"));
  const panels = compare.getAllByRole("region");
  const linked = compare.getByRole("switch", { name: "Linked zoom and pan" });
  expect(linked).toBeDisabled();
  for (const [index, name, cfg] of [[0, "Image 3", "8"], [1, "Image 1", "7"]] as const) {
    const panel = panels[index]!;
    expect(panel).toHaveAccessibleName(name);
    const setting = within(panel).getByText(/^cfg\b/);
    expect(setting).toBeVisible();
    expect(setting).toHaveTextContent(cfg);
    // The full provenance is available separately, outside the differences.
    for (const entry of within(panel).queryAllByText(/shared\.safetensors/)) expect(entry).not.toBeVisible();
    const image = within(panel).getByRole("img", { name });
    Object.defineProperties(image, { naturalWidth: { value: 640 }, naturalHeight: { value: 480 } });
    fireEvent.load(image);
  }
  fireEvent.click(linked);
  expect(linked).toBeChecked();
});

const generated = (id: string, count: number, seed: number) => ({
  id,
  samples: Array.from({ length: count }, (_, i) => ({ id: `${id}s${i + 1}`, number: i + 1, submitted_seeds: { "3.seed": String(seed + i) } })),
  outputs: Array.from({ length: count }, (_, i) => ({ id: `${id}o${i + 1}`, sample: `${id}s${i + 1}`, path: `out/${id}-${i + 1}.png`, media_type: "image/png" })),
  effective_inputs: { cfg: [{ path: `in/${id}.json` }] },
});

it("keeps one change's gallery cumulative and in order, with each file's run, sample and seed", () => {
  // Runs arrive newest first; more samples extend the gallery after the earlier files.
  const change = {
    id: "c1",
    runs: [generated("r2", 1, 90), generated("r1", 2, 10)],
    companions: [{ role: "reference_image", path: "ref/start.png" }],
  } as unknown as Change;
  const pictures = changePictures(change);
  expect(pictures.map((p) => p.path)).toEqual(["ref/start.png", "out/r1-1.png", "out/r1-2.png", "out/r2-1.png"]);
  expect(pictures.slice(1).map((p) => [p.run, p.runNumber, p.sample, p.seed])).toEqual([
    ["r1", 1, "1", "10"],
    ["r1", 1, "2", "11"],
    ["r2", 2, "1", "90"],
  ]);
  expect(pictures[3]).toMatchObject({ change: "c1", sampleId: "r2s1", outputId: "r2o1", inputs: { cfg: "in/r2.json" } });
});

it("names each tile by run and sample and passes the whole cumulative gallery to the viewer", () => {
  const change = { id: "c1", runs: [generated("r2", 1, 90), generated("r1", 2, 10)] } as unknown as Change;
  const pictures = changePictures(change);
  render(<PictureProvider>{pictures.map((p) => <PictureTile key={p.path} picture={p} gallery={pictures} />)}</PictureProvider>);
  const tiles = screen.getAllByRole("button", { name: /^Select / });
  expect(tiles[0]).toHaveAccessibleName(/run r1.*sample 1/);
  expect(tiles[1]).toHaveAccessibleName(/run r1.*sample 2/);
  expect(tiles[2]).toHaveAccessibleName(/run r2.*sample 1/);
  fireEvent.click(screen.getByRole("button", { name: /^View r1-1.png/ }));
  const viewer = screen.getByRole("dialog");
  expect(within(viewer).getByText(/1 of 3/)).toBeInTheDocument();
  fireEvent.keyDown(viewer, { key: "ArrowRight" });
  fireEvent.keyDown(viewer, { key: "ArrowRight" });
  expect(within(viewer).getByText(/3 of 3/)).toBeInTheDocument();
  expect(within(viewer).getByRole("link", { name: "Save original of r2-1.png" })).toBeInTheDocument();
});

it("requests only posters before activation and compares a mixed selection with one player", () => {
  const clips = ["A", "B"].map((label): Picture => ({
    kind: "output", change: "c1", run: "r1", path: label + ".mp4", label, media_type: "video/mp4",
    facts: { kind: "video", media_type: "video/mp4", duration_seconds: 3, has_audio: true },
  }));
  const unknown: Picture = { kind: "output", change: "c1", run: "r1", path: "new.xyz", label: "Other", media_type: "model/xyz" };
  const group = [gallery[0]!, ...clips, unknown];
  const { container } = render(<PictureProvider>
    {group.map(p => <PictureTile compact key={p.path} picture={p} gallery={group} />)}
    <PictureDrawer />
  </PictureProvider>);
  expect(container.querySelectorAll('img[src^="/api/poster?"]')).toHaveLength(2);
  expect(container.querySelector('video,img[src^="/api/file?"][src*=".mp4"]')).toBeNull();
  for (const button of screen.getAllByRole("button", { name: /^Select / })) fireEvent.click(button);
  fireEvent.click(screen.getByRole("button", { name: "Compare" }));
  const dialog = screen.getByRole("dialog");
  expect(dialog.querySelector("video")).toBeNull();
  fireEvent.click(within(dialog).getByRole("button", { name: "Load video: A" }));
  const a = within(dialog).getByLabelText("A", { selector: "video" });
  fireEvent.timeUpdate(a, { target: { currentTime: 1.25 } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Load video: B" }));
  expect(dialog.querySelectorAll("video")).toHaveLength(1);
  expect(a).not.toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole("button", { name: "Load video: A" }));
  const again = within(dialog).getByLabelText("A", { selector: "video" });
  expect(again).toHaveFocus();
  fireEvent.loadedMetadata(again);
  expect(again).toHaveProperty("currentTime", 1.25);
  fireEvent.error(again);
  for (const label of ["A", "Other"]) {
    const region = within(within(dialog).getByRole("region", { name: label }));
    expect(region.getByText("Preview unavailable")).toBeInTheDocument();
    expect(region.getByRole("link", { name: "Save original" })).toHaveAttribute("href", expect.stringContaining("download=true"));
  }
});

it("retries a busy decoder on the same movie and retains sound for playback", async () => {
  const clip: Picture = {kind:"output",change:"C",run:"R",label:"Lake",path:"lake.mp4"};
  const media = {kind:"video",media_type:"video/mp4"};
  vi.mocked(inspectMedia).mockResolvedValueOnce({...media,issue:"busy",reason:"Capacity exhausted"})
    .mockResolvedValueOnce({...media,duration_seconds:3,has_audio:true});
  render(<MediaView active picture={clip}>{null}</MediaView>);
  expect(await screen.findByText("Capacity exhausted")).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"Retry preview"}));
  expect(await screen.findByLabelText("Lake",{selector:"video"})).toHaveAttribute("controls");
  expect(screen.getByText(/3.00 s.*Sound/)).toBeVisible();
});

it("keeps a sound movie playable and downloadable in the picker without assigning it", async () => {
  const choose = vi.fn();
  const path = "comfy/input/waves.mp4";
  vi.mocked(projectUploads).mockResolvedValue([{name:"Waves",id:path,path,size:16,media_type:"video/mp4",
    media:{kind:"video",media_type:"video/mp4",has_audio:true}}]);
  render(<ProjectFiles project="/example" kind="video" choose={choose} disabled={false} />);
  fireEvent.click(screen.getByRole("button",{name:"Project files"}));
  const pick = await screen.findByRole("button",{name:/Waves/});
  expect(pick).toHaveAttribute("aria-disabled","true");
  expect(pick).toHaveTextContent(/cannot preserve sound/);
  const download = screen.getByRole<HTMLAnchorElement>("link",{name:"Save original"});
  expect(download).toHaveAttribute("download");
  const query = new URL(download.href).searchParams;
  expect(query.get("path")).toBe(path);
  expect(query.get("project")).toBe("/example");
  expect(query.get("download")).toBe("true");
  expect(screen.queryByLabelText("Waves",{selector:"video"})).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"View movie"}));
  const player = screen.getByLabelText<HTMLVideoElement>("Waves",{selector:"video"});
  expect(player).toHaveAttribute("controls");
  const playback = new URL(player.src).searchParams;
  expect(playback.get("path")).toBe(path);
  expect(playback.get("project")).toBe("/example");
  expect(playback.has("download")).toBe(false);
  expect(choose).not.toHaveBeenCalled();
});

it("keeps mixed outputs together only for the same recorded change, run and sample in history", () => {
  const output = (path: string, fields: Partial<Pick<Picture, "change" | "run" | "runNumber" | "sample" | "sampleId">> = {}): Picture => ({
    kind: "output", change: "c", run: "r1", runNumber: 1, sample: "1", sampleId: "s",
    path, label: path, ...fields,
  });
  const files = [
    output("a.png"), output("a.mp4"), output("b.png"), output("another.png", { sampleId: "s2", sample: "2" }),
    output("later.png", { run: "r2", runNumber: 2 }), output("other.png", { change: "d" }),
    output("unknown.png", { sampleId: undefined }), output("unpaired.png", { sampleId: undefined }),
  ];
  render(<PictureProvider><PictureRow pictures={files} /></PictureProvider>);
  const selections = (region: HTMLElement) => within(region).getAllByRole("button", { name: /^Select / });
  const samples = screen.getAllByRole("group", { name: /run .*sample/i });
  const shared = samples.map(selections).filter(members => members.length > 1);
  expect(shared).toHaveLength(1);
  const members = shared[0]!;
  expect(members).toHaveLength(3);
  for (const file of files) {
    const button = screen.getByRole("button", { name: name => name.startsWith("Select " + file.path) });
    expect(members.includes(button)).toBe(["a.png", "a.mp4", "b.png"].includes(file.path));
  }
});
