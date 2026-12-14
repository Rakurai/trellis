import { render, screen } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

function studioResponse(body: unknown): typeof globalThis.fetch {
  return async () => Response.json(body);
}

test("the shell renders the studio answer decoded through the generated client", async () => {
  const body = {
    project: { name: "lighthouse", path: "/p/lighthouse", main: { kind: "empty", revision_count: 0 } },
    suggested_directory: "/p/my-project",
  };
  render(<App api={createApiClient({ baseUrl: "http://studio.test", fetch: studioResponse(body) })} />);

  expect(await screen.findByText("Project lighthouse")).toBeInTheDocument();
});

test("the shell says so when no project is open", async () => {
  const body = { project: null, suggested_directory: "/p/my-project" };
  render(<App api={createApiClient({ baseUrl: "http://studio.test", fetch: studioResponse(body) })} />);

  expect(await screen.findByText("No project open")).toBeInTheDocument();
});
