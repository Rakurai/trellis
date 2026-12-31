import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { Chooser } from "./Chooser";
import { studioQueries, type StudioState } from "./studio";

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

  expect(screen.getByRole("button", { name: /^gone/ })).toBeDisabled();
  expect(screen.getByText(/project unavailable/)).toBeInTheDocument();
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
