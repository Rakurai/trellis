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
    project: null, suggested_directory: "/home/me/Projects", adapters: ["comfy"], description: { ...description }, limits: {},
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
  await user.click(screen.getByRole("button", { name: "Remove moth from recent projects" }));

  expect(act.mock.calls).toEqual([["open_project", { path: "/work/kite" }], ["forget_recent", { path: "/work/moth" }]]);
});

it("does not offer to open a recent project whose folder no longer holds one", () => {
  setup([recent("gone", false)]);

  expect(screen.getByRole("button", { name: /^gone/ })).toHaveAttribute("aria-disabled", "true");
});

it("creates with the edited sample count and keeps every other default", async () => {
  const { act, user } = setup([], { defaults: { count: 2, note: "keep" } });

  await user.clear(screen.getByLabelText("Samples per run"));
  await user.type(screen.getByLabelText("Samples per run"), "4");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(act).toHaveBeenCalledWith("create", { path: "/home/me/Projects", name: "Projects", adapter: "comfy", defaults: { count: 4, note: "keep" } });
});

it("fills the directory from the folder browser, naming the exact destination", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ path: "/work", parent: "/", entries: [{ name: "kite", path: "/work/kite", project: true }] })));
  const { act, user } = setup([]);

  await user.click(screen.getByRole("button", { name: "Browse folders" }));
  await user.click(await screen.findByRole("button", { name: "Use this folder" }));
  await waitFor(() => expect(screen.getByLabelText("New project directory")).toHaveValue("/work"));

  expect(screen.getByText(/Creates the empty project “work” in \/work/)).toBeInTheDocument();
  expect(act).not.toHaveBeenCalled();
});
