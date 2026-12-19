import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { refusal, renderStudio, studioView, workspaceRoutes } from "./testSupport";

const none = studioView({ project: null });

test("creating a project sends the typed directory and shows the studio's refusal", async () => {
  const bodies: unknown[] = [];
  renderStudio(
    { "GET /api/studio": () => none, "POST /api/projects": async (request) => (bodies.push(await request.json()), refusal(409, "directory_not_empty", "That directory already holds files.")) },
    { path: "/" },
  );
  const directory = await screen.findByRole("textbox", { name: "Project directory" });
  expect(directory).toHaveValue("/work/new-project");
  await userEvent.clear(directory);
  await userEvent.type(directory, "/work/lighthouse");
  await userEvent.click(screen.getByRole("button", { name: "Create project" }));

  expect(await screen.findByText("That directory already holds files.")).toBeVisible();
  expect(bodies).toEqual([{ directory: "/work/lighthouse" }]);
  expect(screen.getByRole("textbox", { name: "Project directory" })).toHaveValue("/work/lighthouse");
});

test("opening a project that is not one shows why, and opening a good one shows its workspace", async () => {
  let open = false;
  renderStudio(
    {
      ...workspaceRoutes({ "GET /api/studio": () => (open ? studioView() : studioView({ project: null, open_failure: { kind: "directory_missing", message: "The last project is gone." } })) }),
      "POST /api/projects/open": async (request) => {
        const { directory } = (await request.json()) as { directory: string };
        if (directory !== "/work/lighthouse") return refusal(404, "not_a_trellis_project", "That directory is not a Trellis project.");
        open = true;
        return { name: "lighthouse", path: directory };
      },
    },
    { path: "/" },
  );
  expect(await screen.findByText("The last project is gone.")).toBeVisible();
  await userEvent.click(screen.getByRole("tab", { name: "Open a project" }));
  await userEvent.click(screen.getByRole("button", { name: "Open project" }));
  expect(await screen.findByText("That directory is not a Trellis project.")).toBeVisible();

  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await userEvent.clear(directory);
  await userEvent.type(directory, "/work/lighthouse");
  await userEvent.click(screen.getByRole("button", { name: "Open project" }));
  await waitFor(() => expect(screen.getByRole("navigation", { name: "Project sidebar" })).toBeVisible());
  expect(window.location.pathname).toBe("/branch/main");
});
