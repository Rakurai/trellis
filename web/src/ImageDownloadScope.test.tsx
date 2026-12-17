import { act, render, screen, waitFor, within } from "@testing-library/react";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

/* Slice #266, R1 to R3, task #268: a download link belongs to the attempt and slot it was listed for, and the listing is read once per view. */

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };

function attemptWith(id: string) {
  return {
    attempt_id: id,
    state: "complete",
    run_config_version: "v1sha",
    seeds: [1],
    output_count: 1,
    bindings: [],
    progress: null,
    link: `/results/${id}`,
    conversation_position: { kind: "unknown" },
    result: {
      evaluation_version: "ev-1",
      evidence: { kind: "unrecorded" },
      slots: [
        {
          slot_id: "output-1",
          index: 1,
          status: "scored",
          scores: { aesthetic: 0.5 },
          image: { kind: "available", url: `/api/project/attempts/${id}/outputs/output-1/image` },
        },
      ],
      verdicts: [],
      qualification: { qualifies: true, reasons: [] },
    },
  };
}

const listing = (download: object) => ({ slots: [{ slot_id: "output-1", download }] });
const savable = (id: string) => ({
  kind: "available",
  url: `/api/project/attempts/${id}/outputs/output-1/download?sha256=${"ab".repeat(32)}`,
  filename: `trellis-${id}-output-1.png`,
});

function setup() {
  window.history.replaceState(null, "", "/results/a1");
  const studio = fakeStudio({
    project: lighthouse,
    attempts: { a1: attemptWith("a1"), a2: attemptWith("a2") },
    downloads: { a1: listing(savable("a1")), a2: listing({ kind: "unavailable" }) },
  });
  render(<App api={studio.api} />);
  return studio;
}

const listings = (requests: string[]) => requests.filter((request) => request.endsWith("/downloads"));

test("the listing is read once while the result is viewed", async () => {
  const studio = setup();
  const result = await screen.findByRole("region", { name: "Result" });
  await within(result).findByRole("link", { name: "Download Output 1" });
  expect(listings(studio.requests)).toEqual(["GET /api/project/attempts/a1/downloads"]);
});

test("moving to another result shows that result's downloads and never the previous result's link", async () => {
  const studio = setup();
  const first = await screen.findByRole("region", { name: "Result" });
  const link = await within(first).findByRole("link", { name: "Download Output 1" });
  expect(link).toHaveAttribute("href", expect.stringContaining("/attempts/a1/"));

  act(() => {
    window.history.pushState(null, "", "/results/a2");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });

  await waitFor(() => expect(listings(studio.requests)).toContain("GET /api/project/attempts/a2/downloads"));
  const second = await screen.findByRole("region", { name: "Result" });
  expect(await within(second).findByText(/download unavailable/i)).toBeVisible();
  expect(screen.queryByRole("link", { name: /^Download/ })).toBeNull();
});
