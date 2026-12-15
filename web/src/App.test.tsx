import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

interface Reply {
  status: number;
  body: unknown;
}

/** Fakes only the network boundary: a studio that holds at most one project. */
function fakeStudio() {
  let project: unknown = null;
  const creates: string[] = [];
  const refusals: Reply[] = [];
  let held: Promise<void> | null = null;
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio") return Response.json({
        project,
        location: project ? "integration" : null,
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/projects") {
      const { directory } = (await request.json()) as { directory: string };
      creates.push(directory);
      await held;
      const refusal = refusals.shift();
      if (refusal) return Response.json(refusal.body, { status: refusal.status });
      project = { name: directory.split("/").pop(), path: directory, main: { kind: "empty", revision_count: 0 } };
      return Response.json(project, { status: 201 });
    }
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), creates, refusals, hold: (until: Promise<void>) => (held = until) };
}

const notEmpty = (directory: string): Reply => ({
  status: 409,
  body: {
    error: {
      kind: "directory_not_empty",
      message: `${directory} already contains files. Choose a different directory or stop.`,
    },
  },
});

test("the form is prefilled with the suggested directory", async () => {
  render(<App api={fakeStudio().api} />);

  expect(await screen.findByRole("textbox", { name: "Project directory" })).toHaveValue(
    "/home/me/trellis-projects/my-project",
  );
});

test("creating a project replaces the form with the workspace regions", async () => {
  const studio = fakeStudio();
  render(<App api={studio.api} />);
  const user = userEvent.setup();

  const directory = await screen.findByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/scratch/lighthouse");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  expect(studio.creates).toEqual(["/scratch/lighthouse"]);
  expect(within(sidebar).getByText("lighthouse")).toBeVisible();
  expect(within(sidebar).getByRole("link", { name: "Integration" })).toBeVisible();
  expect(within(screen.getByRole("main")).getByRole("heading", { name: "lighthouse" })).toBeVisible();
  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();
  const conversation = screen.getByRole("complementary", { name: "Conversation" });
  expect(within(conversation).getByRole("heading", { name: "Integration" })).toBeVisible();
  expect(await within(conversation).findByText("No messages yet")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Create project" })).not.toBeInTheDocument();
});

test("a refusal is shown in an alert, the path stays editable, and a different directory succeeds", async () => {
  const studio = fakeStudio();
  studio.refusals.push(notEmpty("/scratch/occupied"));
  render(<App api={studio.api} />);
  const user = userEvent.setup();

  const directory = await screen.findByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/scratch/occupied");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "/scratch/occupied already contains files. Choose a different directory or stop.",
  );
  expect(screen.queryByText("Main · empty")).not.toBeInTheDocument();
  expect(directory).toBeEnabled();
  expect(directory).toHaveValue("/scratch/occupied");

  await user.clear(directory);
  await user.type(directory, "/scratch/fresh");
  await user.click(screen.getByRole("button", { name: "Create project" }));

  expect(await within(await screen.findByRole("main")).findByText("Main · empty")).toBeVisible();
  expect(studio.creates).toEqual(["/scratch/occupied", "/scratch/fresh"]);
});

test("while the studio decides, the form is locked", async () => {
  const studio = fakeStudio();
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  let release: () => void = () => undefined;
  studio.hold(new Promise<void>((resolve) => (release = resolve)));

  await user.click(await screen.findByRole("button", { name: "Create project" }));

  expect(screen.getByRole("button", { name: "Create project" })).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "Project directory" })).toBeDisabled();
  release();
  expect(await screen.findByRole("main")).toBeVisible();
});
