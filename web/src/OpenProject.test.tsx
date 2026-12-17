import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/** Fakes only the network boundary: a studio with no project that opens whatever directory it is given. */
function fakeStudio() {
  let project: unknown = null;
  const opens: string[] = [];
  const creates: string[] = [];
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
      project = { name: directory.split("/").pop(), path: directory, read_only: false, main: { kind: "empty", revision_count: 0 } };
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
  };
}

async function chooseOpen(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  return screen.getByRole("textbox", { name: "Project directory" });
}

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

test("a plain-text create failure (500) shows a generic alert in words and the form stays editable", async () => {
  render(<App api={fakeUnstructuredFailure(500, "Internal Server Error")} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Create project" }));

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/could not create the project/i);
  expect(alert).not.toHaveTextContent(/undefined|cannot read|typeerror/i);
  expect(screen.getByRole("textbox", { name: "Project directory" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Create project" })).toBeEnabled();
});
