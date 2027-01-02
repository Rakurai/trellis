import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Chooser } from "./Chooser";
import { StudioFailure, studioQueries, type StudioState } from "./studio";

const recent = (name: string, available = true) => ({ path: `/work/${name}`, name, available });

function setup(recents: StudioState["recent_projects"], description: Record<string, unknown> = {}) {
  const act = vi.fn().mockResolvedValue(undefined);
  const state = {
    project: null, suggested_directory: "/home/me/Trellis", adapters: ["comfy"], description: { ...description }, limits: {},
    service: true, agent: true, errors: [], tabs: [], active: null, changes: [], activity: [], workspaces: [], recent_projects: recents,
  } as unknown as StudioState;
  render(
    <QueryClientProvider client={studioQueries()}>
      <Chooser state={state} act={act} busy={false} saveDraft={vi.fn()} />
    </QueryClientProvider>,
  );
  return { act, user: userEvent.setup() };
}

afterEach(() => vi.unstubAllGlobals());

it("reopens a recent project by its exact path and removes another without opening it", async () => {
  const { act, user } = setup([recent("kite"), recent("moth")]);

  await user.click(screen.getByRole("button", { name: /^kite/ }));
  await user.click(screen.getByRole("button", { name: "Options for moth" }));
  await user.click(screen.getByRole("menuitem", { name: "Remove from Recents" }));

  expect(act.mock.calls).toEqual([["open_project", { path: "/work/kite" }], ["forget_recent", { path: "/work/moth" }]]);
});

it("shows a monogram, not a picture, and switches to a list that names each path", async () => {
  const { user } = setup([recent("kite")]);

  expect(screen.queryByText("/work/kite")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "list view" }));

  expect(screen.getByText("/work/kite")).toBeInTheDocument();
});

it("does not offer to open a recent project whose folder no longer holds one", () => {
  setup([recent("gone", false)]);

  expect(screen.queryByText(/gone/)).not.toBeInTheDocument();
  expect(screen.getByText("No recent projects")).toBeInTheDocument();
});

it("names the project first and derives a normalized folder under the editable root", async () => {
  const { act, user } = setup([], { defaults: { count: 2, note: "keep" } });

  await user.click(screen.getByRole("button", { name: "New project" }));
  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();
  await user.type(screen.getByLabelText("Project name"), "Highland  Drive!");
  expect(screen.getByTestId("project-folder")).toHaveTextContent("/home/me/Trellis/highland-drive");

  await user.click(screen.getByRole("button", { name: "Change…" }));
  await user.clear(screen.getByLabelText("Parent folder"));
  await user.type(screen.getByLabelText("Parent folder"), "/work/");
  expect(screen.getByTestId("project-folder")).toHaveTextContent("/work/highland-drive");

  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenCalledWith("create", { path: "/work/highland-drive", name: "Highland  Drive!", adapter: "comfy", defaults: { count: 2, note: "keep" } });
});

it("creates with the edited sample count from Advanced and keeps every other default", async () => {
  const { act, user } = setup([], { defaults: { count: 2, note: "keep" } });

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.type(screen.getByLabelText("Project name"), "Kite");
  await user.click(screen.getByRole("button", { name: "Advanced" }));
  await user.clear(screen.getByLabelText("Samples per run"));
  await user.type(screen.getByLabelText("Samples per run"), "4");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenCalledWith("create", { path: "/home/me/Trellis/kite", name: "Kite", adapter: "comfy", defaults: { count: 4, note: "keep" } });
});

it("refuses a name whose folder is already a recent project", async () => {
  const { user } = setup([{ path: "/home/me/Trellis/kite", name: "kite", available: true }]);

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.type(screen.getByLabelText("Project name"), "Kite");

  expect(screen.getByText("That project folder already exists.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();
});

it("opens a folder by its typed path and fills it from the folder browser", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ path: "/work", parent: "/", entries: [{ name: "kite", path: "/work/kite", project: true }] })));
  const { act, user } = setup([]);

  await user.click(screen.getByRole("button", { name: "Open folder…" }));
  await user.click(screen.getByRole("button", { name: "Browse folders" }));
  await user.click(await screen.findByRole("button", { name: "Use this folder" }));
  await waitFor(() => expect(screen.getByLabelText("Project directory")).toHaveValue("/work"));
  expect(act).not.toHaveBeenCalled();

  await user.click(screen.getByRole("button", { name: "Open project" }));

  expect(act).toHaveBeenCalledWith("open_project", { path: "/work" });
});

it("retires a failed opening when the operator corrects the folder", async () => {
  const {act,user}=setup([]);
  act.mockRejectedValueOnce(new Error("Folder no longer exists"));
  await user.click(screen.getByRole("button",{name:"Open folder…"}));
  await user.click(screen.getByRole("button",{name:"Open project"}));
  expect(await screen.findByText("Folder no longer exists")).toBeInTheDocument();
  await user.type(screen.getByLabelText("Project directory"),"/another");
  expect(screen.queryByText("Folder no longer exists")).toBeNull();
});

const listing = (path: string, parent: string | null, entries: { name: string; path: string; directory: boolean; version: string | null }[]) =>
  Response.json({ path, parent, entries });
const workflowRoot = listing("/flows", null, [
  { name: "portraits", path: "/flows/portraits", directory: true, version: null },
  { name: "city-night.json", path: "/flows/city-night.json", directory: false, version: "v7" },
]);

it("creates from a browsed workflow in a nested folder, naming the project after the file and sending its version", async () => {
  const fetchMock = vi.fn().mockImplementation(async (request: Request) =>
    new URL(request.url).searchParams.get("path") === "/flows/portraits"
      ? listing("/flows/portraits", "/flows", [{ name: "Kite Study.JSON", path: "/flows/portraits/Kite Study.JSON", directory: false, version: "abc" }])
      : workflowRoot.clone(),
  );
  vi.stubGlobal("fetch", fetchMock);
  const { act, user } = setup([]);

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.click(screen.getByRole("button", { name: "From workflow" }));
  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Browse workflows" }));
  await user.click(await screen.findByRole("button", { name: "Open folder portraits" }));
  await user.click(await screen.findByRole("button", { name: "Kite Study.JSON" }));

  expect(screen.getByLabelText("Project name")).toHaveValue("Kite Study");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenCalledWith("create", {
    path: "/home/me/Trellis/kite-study",
    name: "Kite Study",
    adapter: "comfy",
    defaults: {},
    workflow: { path: "/flows/portraits/Kite Study.JSON", version: "abc" },
  });
});

it("keeps a name the operator typed when a workflow is chosen and sends a typed path without a version", async () => {
  const { act, user } = setup([]);

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.type(screen.getByLabelText("Project name"), "Mine");
  await user.click(screen.getByRole("button", { name: "From workflow" }));
  await user.type(screen.getByLabelText("Workflow path"), "/tmp/other.json");
  expect(screen.getByLabelText("Project name")).toHaveValue("Mine");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenCalledWith("create", {
    path: "/home/me/Trellis/mine",
    name: "Mine",
    adapter: "comfy",
    defaults: {},
    workflow: { path: "/tmp/other.json" },
  });
});

it("creates from an uploaded file's text, and a blank project leaves the workflow out", async () => {
  const { act, user } = setup([]);

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.click(screen.getByRole("button", { name: "From workflow" }));
  const bytes = '{"1":{}}';
  const file = new File([bytes], "Sky.json", { type: "application/json" });
  // jsdom's File has no text(); return the very bytes the file holds.
  Object.defineProperty(file, "text", { value: async () => bytes });
  await user.upload(screen.getByLabelText("Upload a file instead"), file);
  expect(screen.getByLabelText("Project name")).toHaveValue("Sky");
  await user.click(screen.getByRole("button", { name: "Empty" }));
  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();
  await user.type(screen.getByLabelText("Project name"), "Sky");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenCalledWith("create", { path: "/home/me/Trellis/sky", name: "Sky", adapter: "comfy", defaults: {} });
  await user.click(screen.getByRole("button", { name: "From workflow" }));
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenLastCalledWith("create", {
    path: "/home/me/Trellis/sky",
    name: "Sky",
    adapter: "comfy",
    defaults: {},
    workflow: { name: "Sky.json", content: bytes },
  });
});

const refreshedRoot = (version: string, extra: string[] = []) =>
  listing("/flows", null, [
    { name: "city.json", path: "/flows/city.json", directory: false, version },
    ...extra.map((name) => ({ name, path: `/flows/${name}`, directory: false, version: "x" })),
  ]);

it("refreshes the listing when the service refuses a stale version, keeps the name and requires choosing again", async () => {
  let listed = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () => (listed++ === 0 ? refreshedRoot("v1") : refreshedRoot("v2", ["dusk.json"]))),
  );
  const { act, user } = setup([]);
  act.mockRejectedValueOnce(new StudioFailure([{field:"workflow.version",message:"Source updated"}]));

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.click(screen.getByRole("button", { name: "From workflow" }));
  await user.click(screen.getByRole("button", { name: "Browse workflows" }));
  await user.click(await screen.findByRole("button", { name: "city.json" }));
  expect(screen.getByRole("button", { name: "city.json", pressed: true })).toBeInTheDocument();
  await user.clear(screen.getByLabelText("Project name"));
  await user.type(screen.getByLabelText("Project name"), "Night lights");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(await screen.findByRole("button", { name: "dusk.json" })).toBeInTheDocument();
  expect(screen.getByLabelText("Project name")).toHaveValue("Night lights");
  expect(screen.getByLabelText("Workflow path")).toHaveValue("");
  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();

  await user.click(screen.getByRole("button", { name: "city.json", pressed: false }));
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenLastCalledWith("create", {
    path: "/home/me/Trellis/night-lights",
    name: "Night lights",
    adapter: "comfy",
    defaults: {},
    workflow: { path: "/flows/city.json", version: "v2" },
  });
});

it("shows any other refusal as an error and keeps the chosen version", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => refreshedRoot("v1")));
  const { act, user } = setup([]);
  act.mockRejectedValueOnce(new Error("Adapter is not installed"));

  await user.click(screen.getByRole("button", { name: "New project" }));
  await user.click(screen.getByRole("button", { name: "From workflow" }));
  await user.click(screen.getByRole("button", { name: "Browse workflows" }));
  await user.click(await screen.findByRole("button", { name: "city.json" }));
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(await screen.findByText("Adapter is not installed")).toBeInTheDocument();
  expect(screen.getByLabelText("Workflow path")).toHaveValue("/flows/city.json");
});
