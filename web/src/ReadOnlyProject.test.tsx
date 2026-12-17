import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * An external Optimus target is read-only in the workspace (slice #260, S7.1, S7.3). The wire contract these tests fake, which
 * Pydantic owns, in addition to the browse contract `RunThreads.test.tsx` documents:
 *   ProjectView.read_only  boolean, true for an external target and false for a Studio project
 * The copy fixed here: a read-only project shows a status region named "Read-only project" whose text says the project is
 * read-only and why Studio actions are unavailable, on every address a person can reach (Integration, a fork, a result, a Main
 * revision, a browse address, an unknown address). It shows no message box, no reference form and no control that changes the
 * project there, and it sends no request that is not a GET, except opening the project and reporting the session's location.
 * A Studio project keeps its message box and shows no such region. Direct links cannot re-enable a control.
 */

const RUN = { id: "r-older", branch: "clo/experiments/run-20261201-101500" };
const COMMIT = "a".repeat(40);

type Method = { method: string; path: string };

function fakeProject(readOnly: boolean) {
  const sent: Method[] = [];
  let project: unknown = null;
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    sent.push({ method: request.method, path });
    if (path === "/api/studio")
      return Response.json({ project, location: project ? "integration" : null, open_failure: null, suggested_directory: "/home/me/p" });
    if (path === "/api/projects/open") {
      project = { name: "lighthouse", path: "/projects/lighthouse", read_only: readOnly, main: { kind: "empty", revision_count: 0 } };
      return Response.json(project);
    }
    if (path === "/api/project/location") return Response.json({ location: "integration" });
    if (path === "/api/project/conversations/integration")
      return Response.json({ id: "integration", title: "Integration", revision: 0, entries: [] });
    if (path === "/api/project/forks") return Response.json({ forks: [] });
    if (path === "/api/project/references") return Response.json({ references: [] });
    if (path === "/api/project/runs")
      return Response.json({ runs: [{ ...RUN, baseline: { status: "not_recorded" }, experiments: [{ commit: COMMIT, experiment: "exp-001", outcome: "success" }] }] });
    return new Response(null, { status: 404 });
  };
  return { api: createApiClient({ baseUrl: "http://studio.test", fetch }), sent };
}

async function openAt(address: string, readOnly: boolean) {
  const target = fakeProject(readOnly);
  window.history.replaceState(null, "", "/");
  render(<App api={target.api} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));
  await screen.findByRole("navigation", { name: "Project sidebar" });
  window.history.pushState(null, "", address);
  window.dispatchEvent(new PopStateEvent("popstate"));
  return target;
}

const ADDRESSES = ["/integration", "/forks/fork-1", "/results/attempt-1", "/main/revisions/1", `/runs/${RUN.id}`, `/runs/${RUN.id}/experiments/${COMMIT}`, "/nowhere"];

test.each(ADDRESSES)("a read-only project at %s says why Studio actions are unavailable and offers no message box or reference form", async (address) => {
  const { sent } = await openAt(address, true);

  const notice = await screen.findByRole("status", { name: "Read-only project" });
  expect(within(notice).getByText(/read-only/i)).toBeInTheDocument();
  expect(screen.queryByRole("textbox", { name: "Message" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  expect(screen.queryByLabelText("Reference image")).toBeNull();
  const writes = sent.filter(({ method, path }) => method !== "GET" && path !== "/api/projects/open" && path !== "/api/project/location");
  expect(writes).toEqual([]);
});

test("a read-only project still lists its runs and shows the selected experiment", async () => {
  await openAt(`/runs/${RUN.id}/experiments/${COMMIT}`, true);

  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  expect(await within(sidebar).findByRole("list", { name: "Runs" })).toBeInTheDocument();
  expect(await screen.findByRole("region", { name: "Message subject" })).toBeInTheDocument();
});

test("a Studio project keeps its message box and shows no read-only notice", async () => {
  await openAt("/integration", false);

  expect(await screen.findByRole("textbox", { name: "Message" })).toBeInTheDocument();
  expect(screen.queryByRole("status", { name: "Read-only project" })).toBeNull();
});
