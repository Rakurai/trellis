import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

/*
 * Slice #283, R3 and R4: saving one original retained image from a result. The wire contract these tests fake, which
 * Pydantic owns (stated in tests/download_support.py): an available slot image may carry
 *   download: { url, sha256, filename }
 * and the server alone decides what is savable. The result shows, inside the figure of each output whose image carries a
 * download, a native link named "Download Output <n>" that points at the given url and carries the given filename. The
 * link does not depend on the output's status, score or acceptance, and the picture stays as it was. An output with no
 * image shows no link. The link is a plain anchor, so the browser saves it on the operator's click or Enter: rendering or
 * activating it asks the studio for nothing else.
 */

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };

const available = (n: number) => ({
  kind: "available",
  url: `/api/project/attempts/a1/outputs/output-${n}/image`,
  download: {
    url: `/api/project/attempts/a1/outputs/output-${n}/download?sha256=${String(n).repeat(64)}`,
    sha256: String(n).repeat(64),
    filename: `trellis-a1-output-${n}.png`,
  },
});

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
  error_details: { state: "not_recorded" },
  result: {
    evaluation_version: "ev-1",
    evidence: { kind: "unrecorded" },
    slots: [
      { slot_id: "output-1", index: 1, status: "scored", scores: { aesthetic: 0.05 }, image: available(1) },
      { slot_id: "output-2", index: 2, status: "evaluation_failed_with_image", image: available(2) },
      { slot_id: "output-3", index: 3, status: "scored", scores: { aesthetic: 0.9 }, image: { kind: "unavailable" } },
      { slot_id: "output-4", index: 4, status: "render_failed" },
    ],
    verdicts: [],
    qualification: { qualifies: false, reasons: [] },
  },
};

async function openResult() {
  window.history.replaceState(null, "", "/results/a1");
  const studio = fakeStudio({ project: lighthouse, attempts: { a1: attempt } });
  render(<App api={studio.api} />);
  const result = await screen.findByRole("region", { name: "Result" });
  return { studio, result };
}

test("each output whose image carries a download has a labelled native link in its own figure, whatever its score or status", async () => {
  const { result } = await openResult();

  const scoredBadly = await within(within(result).getByRole("figure", { name: "Output 1" })).findByRole("link", {
    name: /^Download Output 1/,
  });
  expect(scoredBadly).toHaveAttribute("href", available(1).download.url);
  expect(scoredBadly).toHaveAttribute("download", "trellis-a1-output-1.png");
  const unscored = within(within(result).getByRole("figure", { name: "Output 2" })).getByRole("link", {
    name: /^Download Output 2/,
  });
  expect(unscored).toHaveAttribute("href", available(2).download.url);
  expect(unscored).toHaveAttribute("download", "trellis-a1-output-2.png");
  expect(within(result).getAllByRole("link", { name: /^Download/ })).toHaveLength(2);
  expect(within(within(result).getByRole("figure", { name: "Output 1" })).getByRole("img", { name: "Output 1" })).toHaveAttribute(
    "src",
    available(1).url,
  );
});

test("an output with no available image shows no link while its neighbors keep theirs", async () => {
  const { result } = await openResult();
  await within(result).findAllByRole("link", { name: /^Download/ });

  for (const name of ["Output 3", "Output 4"]) {
    expect(within(within(result).getByRole("figure", { name: name })).queryByRole("link", { name: /Download/ })).toBeNull();
  }
  expect(within(result).getByText("Image unavailable")).toBeVisible();
});

test("the link is reached and activated from the keyboard and asks the studio for nothing", async () => {
  const { studio, result } = await openResult();
  const link = await within(result).findByRole("link", { name: /^Download Output 1/ });
  link.addEventListener("click", (event) => event.preventDefault()); // the browser saves it; jsdom does not navigate
  await waitFor(() => expect(studio.viewed).toEqual(["results/a1"]));
  const before = [...studio.requests];
  const activations: string[] = [];
  link.addEventListener("click", () => activations.push("click"));

  link.focus();
  expect(link).toHaveFocus();
  await userEvent.keyboard("{Enter}");

  expect(activations).toEqual(["click"]);
  expect(studio.requests).toEqual(before);
  expect(studio.requests.filter((request) => request.includes("/download"))).toEqual([]);
  expect(studio.viewed).toEqual(["results/a1"]);
  expect(screen.getByRole("region", { name: "Result" })).toBeVisible();
});

test("the tab key moves from one output's download link to the next", async () => {
  const { result } = await openResult();
  const first = await within(result).findByRole("link", { name: /^Download Output 1/ });
  const second = within(result).getByRole("link", { name: /^Download Output 2/ });

  first.focus();
  await userEvent.tab();

  expect(second).toHaveFocus();
});
