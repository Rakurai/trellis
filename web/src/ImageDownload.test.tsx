import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

/*
 * Slice #266, R1 to R3: saving one retained image from a result. The wire contract these tests fake, which Pydantic owns
 * (stated in tests/download_support.py): `GET /api/project/attempts/<id>/downloads` answers
 *   { slots: [{ slot_id, download: { kind: "available", url, filename } | { kind: "unavailable" } }] }
 * and the server alone decides what is savable. The result shows a download link inside the figure of each output whose
 * download is available, named "Download Output <n>", pointing at the listed url and carrying the listed filename. An
 * output whose download is unavailable shows its image as before and, in words, that its download is unavailable. The link
 * is a plain link, so the browser saves it on the operator's click: rendering or clicking it asks the studio for nothing
 * else, and an unreadable listing leaves the result as it was.
 */

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };
const image = (n: number) => ({ kind: "available", url: `/api/project/attempts/a1/outputs/output-${n}/image` });

const attempt = {
  attempt_id: "a1",
  state: "complete",
  run_config_version: "v1sha",
  seeds: [1234],
  output_count: 4,
  bindings: [],
  progress: null,
  link: "/results/a1",
  conversation_position: { kind: "unknown" },
  result: {
    evaluation_version: "ev-1",
    evidence: { kind: "unrecorded" },
    slots: [
      { slot_id: "output-1", index: 1, status: "scored", scores: { aesthetic: 0.8125 }, image: image(1) },
      { slot_id: "output-2", index: 2, status: "evaluation_failed_with_image", image: image(2) },
      { slot_id: "output-3", index: 3, status: "scored", scores: { aesthetic: 0.5 }, image: image(3) },
      { slot_id: "output-4", index: 4, status: "render_failed" },
    ],
    verdicts: [],
    qualification: { qualifies: true, reasons: [] },
  },
};

const downloads = {
  slots: [
    {
      slot_id: "output-1",
      download: {
        kind: "available",
        url: `/api/project/attempts/a1/outputs/output-1/download?sha256=${"ab".repeat(32)}`,
        filename: "trellis-a1-output-1.png",
      },
    },
    {
      slot_id: "output-2",
      download: {
        kind: "available",
        url: `/api/project/attempts/a1/outputs/output-2/download?sha256=${"cd".repeat(32)}`,
        filename: "trellis-a1-output-2.png",
      },
    },
    { slot_id: "output-3", download: { kind: "unavailable" } },
    { slot_id: "output-4", download: { kind: "unavailable" } },
  ],
};

async function openResult(listing: Record<string, object> | undefined = { a1: downloads }) {
  window.history.replaceState(null, "", "/results/a1");
  const studio = fakeStudio({ project: lighthouse, attempts: { a1: attempt }, downloads: listing });
  render(<App api={studio.api} />);
  const result = await screen.findByRole("region", { name: "Result" });
  return { studio, result };
}

test("each output the studio lists as savable has a labelled download link in its own figure, and the rest have none", async () => {
  const { result } = await openResult();

  const first = await within(within(result).getByRole("figure", { name: "Output 1" })).findByRole("link", { name: /^Download Output 1/ });
  expect(first).toHaveAttribute("href", downloads.slots[0]?.download.url);
  expect(first).toHaveAttribute("download", "trellis-a1-output-1.png");
  const second = within(within(result).getByRole("figure", { name: "Output 2" })).getByRole("link", { name: /^Download Output 2/ });
  expect(second).toHaveAttribute("href", downloads.slots[1]?.download.url);
  expect(second).toHaveAttribute("download", "trellis-a1-output-2.png");
  expect(within(result).getAllByRole("link", { name: /^Download/ })).toHaveLength(2);

  const withheld = within(result).getByRole("figure", { name: "Output 3" });
  expect(within(withheld).queryByRole("link", { name: /Download/ })).toBeNull();
  expect(within(withheld).getByText(/download unavailable/i)).toBeVisible();
  expect(within(withheld).getByRole("img", { name: "Output 3" })).toBeVisible();
  const failed = within(result).getByRole("figure", { name: "Output 4" });
  expect(within(failed).queryByRole("link", { name: /Download/ })).toBeNull();
});

test("showing the links and pressing one asks the studio for nothing and leaves the selection, location and project alone", async () => {
  const { studio, result } = await openResult();
  const link = await within(result).findByRole("link", { name: /^Download Output 1/ });
  link.addEventListener("click", (event) => event.preventDefault()); // the browser saves it; jsdom does not navigate
  await waitFor(() => expect(studio.viewed).toEqual(["results/a1"]));
  const before = [...studio.requests];

  await userEvent.click(link);

  expect(studio.requests).toEqual(before);
  expect(studio.requests.filter((request) => request.includes("/download?") || request.endsWith("/download"))).toEqual([]);
  expect(studio.viewed).toEqual(["results/a1"]);
  expect(screen.getByRole("region", { name: "Result" })).toBeVisible();
});

test("a listing the studio cannot give leaves the result and its pictures as they were, with no download link", async () => {
  const { studio, result } = await openResult({});
  await waitFor(() => expect(studio.requests).toContain("GET /api/project/attempts/a1/downloads"));

  expect(await within(result).findByRole("img", { name: "Output 1" })).toBeVisible();
  expect(within(result).getByRole("img", { name: "Output 3" })).toBeVisible();
  expect(within(result).queryByRole("link", { name: /^Download/ })).toBeNull();
  expect(within(result).getByText(/aesthetic: 0.8125/)).toBeVisible();
});
