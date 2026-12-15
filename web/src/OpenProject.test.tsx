import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

interface Reply {
  status: number;
  body: unknown;
}

/** Fakes only the network boundary: a studio with no project that answers open requests from a queue of refusals. */
function fakeStudio() {
  let project: unknown = null;
  const opens: string[] = [];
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
    if (path === "/api/projects/open" || path === "/api/projects") {
      const { directory } = (await request.json()) as { directory: string };
      (path === "/api/projects" ? creates : opens).push(directory);
      await held;
      const refusal = refusals.shift();
      if (refusal) return Response.json(refusal.body, { status: refusal.status });
      project = { name: directory.split("/").pop(), path: directory, main: { kind: "empty", revision_count: 0 } };
      return Response.json(project, { status: path === "/api/projects" ? 201 : 200 });
    }
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    return new Response(null, { status: 404 });
  };
  return {
    api: createApiClient({ baseUrl: "http://studio.test", fetch }),
    opens,
    creates,
    refusals,
    hold: (until: Promise<void>) => (held = until),
  };
}

const refusal = (status: number, kind: string, message: string): Reply => ({ status, body: { error: { kind, message } } });

async function chooseOpen(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  return screen.getByRole("textbox", { name: "Project directory" });
}

test("the operator can switch to opening a project and the path field offers the suggested directory", async () => {
  render(<App api={fakeStudio().api} />);
  const user = userEvent.setup();

  const directory = await chooseOpen(user);

  expect(directory).toHaveValue("/home/me/trellis-projects/my-project");
  expect(screen.getByRole("button", { name: "Open project" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Create project" })).not.toBeInTheDocument();
});

test("opening a typed path shows the workspace a created project shows", async () => {
  const studio = fakeStudio();
  render(<App api={studio.api} />);
  const user = userEvent.setup();

  const directory = await chooseOpen(user);
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));

  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  expect(studio.opens).toEqual(["/projects/lighthouse"]);
  expect(studio.creates).toEqual([]);
  expect(within(sidebar).getByText("lighthouse")).toBeVisible();
  expect(within(sidebar).getByRole("link", { name: "Integration" })).toBeVisible();
  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();
  const conversation = screen.getByRole("complementary", { name: "Conversation" });
  expect(await within(conversation).findByText("No messages yet")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Open project" })).not.toBeInTheDocument();
});

test.each([
  [404, "directory_missing", "/gone does not exist. Check the path or choose another directory."],
  [422, "directory_unreadable", "/locked cannot be read. Fix its permissions or choose another directory."],
  [422, "not_a_trellis_project", "/plain is not a Trellis project. Choose a project, or create one."],
  [409, "project_open_elsewhere", "/busy is open in another studio. Close it there, then open it again."],
])("a %i %s refusal is shown in words, never as a project, and the path stays editable", async (status, kind, message) => {
  const studio = fakeStudio();
  const path = message.split(" ")[0] ?? "";
  studio.refusals.push(refusal(status, kind, message));
  render(<App api={studio.api} />);
  const user = userEvent.setup();

  const directory = await chooseOpen(user);
  await user.clear(directory);
  await user.type(directory, path);
  await user.click(screen.getByRole("button", { name: "Open project" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByText("Main · empty")).not.toBeInTheDocument();
  expect(screen.queryByRole("navigation", { name: "Project sidebar" })).not.toBeInTheDocument();
  expect(directory).toBeEnabled();
  expect(directory).toHaveValue(path);

  await user.click(screen.getByRole("button", { name: "Open project" }));
  expect(await within(await screen.findByRole("main")).findByText("Main · empty")).toBeVisible();
  expect(studio.opens).toEqual([path, path]);
});

test("while the studio decides, the open form is locked", async () => {
  const studio = fakeStudio();
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  let release: () => void = () => undefined;
  studio.hold(new Promise<void>((resolve) => (release = resolve)));
  await chooseOpen(user);

  await user.click(screen.getByRole("button", { name: "Open project" }));

  expect(screen.getByRole("button", { name: "Open project" })).toBeDisabled();
  expect(screen.getByRole("textbox", { name: "Project directory" })).toBeDisabled();
  release();
  expect(await screen.findByRole("main")).toBeVisible();
});

test("an open refusal does not carry over to the create form", async () => {
  const studio = fakeStudio();
  studio.refusals.push(refusal(404, "directory_missing", "/gone does not exist. Check the path or choose another directory."));
  render(<App api={studio.api} />);
  const user = userEvent.setup();
  await chooseOpen(user);
  await user.click(screen.getByRole("button", { name: "Open project" }));
  await screen.findByRole("alert");

  await user.click(screen.getByRole("tab", { name: "Create a project" }));

  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create project" })).toBeVisible();
});

/** A studio whose project requests are answered by a proxy or crash with a body that is not the studio's error shape. */
function fakeUnstructuredFailure(status: number, body: string) {
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project: null,
        location: null,
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/projects" || path === "/api/projects/open")
      return new Response(body, { status, headers: { "Content-Type": "text/plain" } });
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

test.each([
  ["create", 500, "Create project", "Internal Server Error"],
  ["create", 403, "Create project", "Forbidden by proxy"],
  ["open", 500, "Open project", "Internal Server Error"],
])("a plain-text %s failure (%i) shows a generic alert in words and the form stays editable", async (kind, status, button, body) => {
  render(<App api={fakeUnstructuredFailure(status, body)} />);
  const user = userEvent.setup();
  if (kind === "open") await user.click(await screen.findByRole("tab", { name: "Open a project" }));

  await user.click(await screen.findByRole("button", { name: button }));

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/could not (create|open) the project/i);
  expect(alert).not.toHaveTextContent(/undefined|cannot read|typeerror/i);
  expect(screen.getByRole("textbox", { name: "Project directory" })).toBeEnabled();
  expect(screen.getByRole("button", { name: button })).toBeEnabled();
});
