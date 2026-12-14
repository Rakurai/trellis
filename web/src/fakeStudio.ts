import { createApiClient } from "./api/client";

interface Failure {
  kind: string;
  message: string;
}

interface Options {
  /** The project the studio already holds when the page loads. */
  project?: { name: string; path: string };
  /** What the studio reports about the recorded or given project that failed to open. */
  openFailure?: Failure;
}

const knownLocations = ["integration"];

/** Fakes only the network boundary: one studio, at most one open project, and the locations a project has. */
export function fakeStudio(options: Options = {}) {
  let project: { name: string; path: string; main: { kind: "empty"; revision_count: 0 } } | null = options.project
    ? { ...options.project, main: { kind: "empty", revision_count: 0 } }
    : null;
  let openFailure: Failure | null = options.openFailure ?? null;
  const viewed: string[] = [];
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project,
        location: project ? "integration" : null,
        open_failure: openFailure,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === "/api/projects/open") {
      const { directory } = (await request.json()) as { directory: string };
      project = { name: directory.split("/").pop() ?? directory, path: directory, main: { kind: "empty", revision_count: 0 } };
      openFailure = null;
      return Response.json(project);
    }
    if (path === "/api/project/location" && request.method === "PUT") {
      const { location } = (await request.json()) as { location: string };
      viewed.push(location);
      if (!knownLocations.includes(location))
        return Response.json(
          { error: { kind: "location_not_found", message: `This project has no location called ${location}.` } },
          { status: 404 },
        );
      return Response.json({ location });
    }
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", messages: [] });
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), viewed };
}
