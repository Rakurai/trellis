import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * The conversation position shown with a result (slice #134, R1). The wire contract these tests fake, which Pydantic
 * owns: an attempt has `conversation_position`, and once it has a result so does `result.conversation_position`, both
 * with one value, one of
 *   { kind: "at_revision", revision: N }   the Integration thread had N records when the position was taken (A17,
 *                                          PROVISIONAL, flagged for the lead)
 *   { kind: "empty" }                      the thread had no record at all
 *   { kind: "unknown" }                    an attempt recorded before positions existed
 *
 * The copy is fixed here and awaits the lead's confirmation. The result address shows one line in the Result section,
 * for every state of the attempt, whether or not it has a result yet:
 *   at_revision N  "Conversation position: after N records of the Integration conversation", and "after 1 record"
 *                  when N is 1
 *   empty          "Conversation position: the start, before any message was sent"
 *   unknown        "Conversation position: not recorded"
 * and never the raw words "at_revision", "empty" or "unknown". The line is read-only: it adds no button or link.
 */

const ATTEMPT = "/api/project/attempts/a1";

const scored = {
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125 },
  image: { kind: "available", url: `${ATTEMPT}/outputs/output-1/image` },
};

const attempt = (position: object, over: object = {}) => ({
  attempt_id: "a1",
  state: "complete",
  failed: false,
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 1,
  bindings: [],
  progress: null,
  link: "/results/a1",
  conversation_position: position,
  result: {
    evaluation_version: "ev-1",
    conversation_position: position,
    slots: [scored],
    verdicts: [],
    qualification: { qualifies: true, reasons: [] },
  },
  ...over,
});

function studio(body: object) {
  const fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    if (path === "/api/studio")
      return Response.json({
        project: { name: "lighthouse", path: "/projects/lighthouse", main: { kind: "empty", revision_count: 0 } },
        location: "integration",
        open_failure: null,
        suggested_directory: "/home/me/trellis-projects/my-project",
      });
    if (path === ATTEMPT) return Response.json(body);
    return new Response(null, { status: 404 });
  };
  return createApiClient({ baseUrl: "http://studio.test", fetch });
}

const open = async (body: object) => {
  window.history.replaceState(null, "", "/results/a1");
  render(<App api={studio(body)} />);
  return within(await screen.findByRole("region", { name: "Result" }));
};

test.each([
  [{ kind: "at_revision", revision: 1 }, "Conversation position: after 1 record of the Integration conversation"],
  [{ kind: "at_revision", revision: 4 }, "Conversation position: after 4 records of the Integration conversation"],
  [{ kind: "at_revision", revision: 12 }, "Conversation position: after 12 records of the Integration conversation"],
  [{ kind: "empty" }, "Conversation position: the start, before any message was sent"],
  [{ kind: "unknown" }, "Conversation position: not recorded"],
])("the result says where in the conversation it came from, in words: %j", async (position, words) => {
  const result = await open(attempt(position));

  expect(await result.findByText(words)).toBeVisible();
  expect(result.queryByText(/at_revision|^empty$|^unknown$/)).toBeNull();
});

test("an attempt still running already says its conversation position, and the line adds no action", async () => {
  const running = attempt(
    { kind: "at_revision", revision: 8 },
    { state: "running", progress: { completed: 0, total: 1 }, result: null },
  );

  const result = await open(running);

  expect(await result.findByText("Conversation position: after 8 records of the Integration conversation")).toBeVisible();
  expect(result.queryAllByRole("button")).toHaveLength(0);
});
