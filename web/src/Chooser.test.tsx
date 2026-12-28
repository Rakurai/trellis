import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { type Handler, renderStudio, studioView, workspaceRoutes } from "./testSupport";

const plugins = { plugins: ["example-image", "sketch"], default: "example-image" };

/** What the studio sends when Optimus said NOT_A_PROJECT or another refusal, with Optimus's own code. */
const optimusSays = (status: number, kind: string, code: string, message: string) =>
  new Response(JSON.stringify({ error: { kind, message, optimus: { code, category: "", stage: "", guidance: "" } } }), { status });

const chooser = (overrides: Record<string, Handler> = {}) =>
  workspaceRoutes({
    "GET /api/studio": () => studioView({ project: null, open_failure: { kind: "directory_missing", message: "The last project is gone." } }),
    "GET /api/plugins": () => plugins,
    ...overrides,
  });

async function fillDirectory(value: string) {
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await userEvent.clear(directory);
  await userEvent.type(directory, value);
}

test("a folder Optimus says is not a project offers creation there, and any other refusal shows Optimus's own words", async () => {
  renderStudio(
    chooser({
      "POST /api/projects/open": async (request) => {
        const { directory } = (await request.json()) as { directory: string };
        return directory === "/work/busy"
          ? optimusSays(422, "record_refused", "BUSY", "Another run holds the project.")
          : optimusSays(422, "not_a_project", "NOT_A_PROJECT", `No Optimus project at ${directory}.`);
      },
    }),
    { path: "/" },
  );
  expect(await screen.findByText("The last project is gone.")).toBeVisible();
  await userEvent.click(screen.getByRole("tab", { name: "Open a project" }));
  await fillDirectory("/work/new");
  await userEvent.click(screen.getByRole("button", { name: "Open project" }));
  expect(await screen.findByText("No Optimus project at /work/new.")).toBeVisible();

  await userEvent.click(screen.getByRole("button", { name: "Create a project in this folder" }));
  expect(screen.getByRole("tab", { name: "Create a project" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("textbox", { name: "Project directory" })).toHaveValue("/work/new");

  await userEvent.click(screen.getByRole("tab", { name: "Open a project" }));
  await fillDirectory("/work/busy");
  await userEvent.click(screen.getByRole("button", { name: "Open project" }));
  expect(await screen.findByText("Another run holds the project.")).toBeVisible();
  expect(screen.getByText(/BUSY/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Create a project in this folder" })).toBeNull();
});

test("creating a project names it, takes a plugin from Optimus's list with the first as the default and an optional starting artifact, and opens it", async () => {
  let made: unknown = null;
  renderStudio(
    chooser({
      "GET /api/studio": () => (made ? studioView() : studioView({ project: null })),
      "POST /api/projects": async (request) => ((made = await request.json()), { name: "lighthouse", path: "/work/lighthouse" }),
    }),
    { path: "/" },
  );
  const plugin = await screen.findByRole("combobox", { name: "Plugin" });
  expect(plugin).toHaveValue("example-image");
  expect(screen.getByRole("textbox", { name: "Project name" })).toHaveValue("new-project");
  await fillDirectory("/work/lighthouse");
  const name = screen.getByRole("textbox", { name: "Project name" });
  await userEvent.clear(name);
  await userEvent.type(name, "Lighthouse");
  await userEvent.selectOptions(plugin, "sketch");
  await userEvent.type(screen.getByRole("textbox", { name: "Starting artifact (optional)" }), "/work/seed.json");
  await userEvent.click(screen.getByRole("button", { name: "Create project" }));

  await waitFor(() => expect(screen.getByRole("navigation", { name: "Project sidebar" })).toBeVisible());
  expect(made).toEqual({ directory: "/work/lighthouse", name: "Lighthouse", plugin: "sketch", initial_artifact: "/work/seed.json" });
  expect(window.location.pathname).toBe("/branch/main");
});

test("with no starting artifact the request says so, and Optimus's refusal of the start shows its code and message", async () => {
  const bodies: unknown[] = [];
  renderStudio(
    chooser({
      "POST /api/projects": async (request) => (bodies.push(await request.json()), optimusSays(422, "start_refused", "INVALID_REQUEST", "The folder is not fit to start.")),
    }),
    { path: "/" },
  );
  await screen.findByRole("combobox", { name: "Plugin" });
  await userEvent.click(screen.getByRole("button", { name: "Create project" }));

  expect(await screen.findByText("The folder is not fit to start.")).toBeVisible();
  expect(screen.getByText(/INVALID_REQUEST/)).toBeVisible();
  expect(bodies).toEqual([{ directory: "/work/new-project", name: "new-project", plugin: "example-image", initial_artifact: null }]);
});

test("when Optimus cannot list the plugins the chooser says why and offers no plugin to create with", async () => {
  renderStudio(
    chooser({ "GET /api/plugins": () => optimusSays(422, "record_refused", "BUSY", "Optimus is busy.") }),
    { path: "/" },
  );
  expect(await screen.findByText("Optimus is busy.")).toBeVisible();
  expect(screen.queryByRole("combobox", { name: "Plugin" })).toBeNull();
  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();
});
