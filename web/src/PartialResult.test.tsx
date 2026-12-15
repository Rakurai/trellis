import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { createApiClient } from "./api/client";

/*
 * Partial and failed renders shown honestly (slice #96, R1, R3, R5). The wire contract these tests fake, which
 * Pydantic owns: each result slot, in slot order, has { slot_id, index, status } and the rest depends on the status:
 *   "scored"                          scores, image
 *   "evaluation_failed_with_image"    image
 *   "evaluation_failed_without_image", "render_failed", "missing"   nothing more
 * where image is { kind: "available", url } or { kind: "unavailable" }.
 *
 * Each slot is a figure named "Output <n>" and keeps its place. The copy is fixed here, one explanation per figure:
 *   missing                           "Missing. The engine produced no output for this slot."
 *   render_failed                     "Render failed. The engine could not render this output."
 *   evaluation_failed_with_image      "Evaluation failed. The image was rendered but could not be scored." and the image
 *   evaluation_failed_without_image   "Evaluation failed. The output could not be scored and no image was kept."
 *   scored, a check failed for it     "Low score. A check failed for this output." (derived from the result's verdicts)
 *   image unavailable                 "Image unavailable" in place of the image; the slot's scores and status still show
 * When every slot is missing the result also says "The run ended without producing any usable output."
 */

const imageUrl = (n: number) => `/api/project/attempts/a1/outputs/output-${n}/image`;
const available = (n: number) => ({ kind: "available", url: imageUrl(n) });
const base = (n: number, status: string) => ({ slot_id: `output-${n}`, index: n, status });

const scored = (n: number, image: object = available(n)) => ({
  ...base(n, "scored"),
  scores: { aesthetic: 0.25 },
  image,
});

function attempt(slots: object[], verdicts: object[] = []) {
  return {
    attempt_id: "a1",
    state: "complete",
    run_config_version: "v1sha",
    seeds: slots.map((_, i) => i + 1),
    output_count: slots.length,
    bindings: [],
    progress: null,
    link: "/results/a1",
    conversation_position: { kind: "unknown" },
    result: {
      evaluation_version: "ev-1",
      slots,
      verdicts,
      qualification: { qualifies: false, reasons: [] },
    },
  };
}

function renderResult(body: object) {
  window.history.replaceState(null, "", "/results/a1");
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
    if (path === "/api/project/attempts/a1") return Response.json(body);
    return new Response(null, { status: 404 });
  };
  render(<App api={createApiClient({ baseUrl: "http://studio.test", fetch })} />);
}

const figure = async (n: number) => within(await screen.findByRole("figure", { name: `Output ${n}` }));

const failedFloor = {
  check_id: "floor",
  label: "Floor",
  kind: "required",
  scope: "per_output",
  slot_id: "output-1",
  verdict: "failed",
};

test("every slot keeps its place and each failure kind and a low score is explained in its own words", async () => {
  renderResult(
    attempt(
      [
        scored(1),
        base(2, "render_failed"),
        { ...base(3, "evaluation_failed_with_image"), image: available(3) },
        base(4, "evaluation_failed_without_image"),
        base(5, "missing"),
        scored(6),
      ],
      [failedFloor],
    ),
  );

  await screen.findByRole("figure", { name: "Output 1" });
  expect(screen.getAllByRole("figure").map((item) => item.getAttribute("aria-label"))).toEqual([
    "Output 1",
    "Output 2",
    "Output 3",
    "Output 4",
    "Output 5",
    "Output 6",
  ]);
  expect((await figure(1)).getByText("Low score. A check failed for this output.")).toBeVisible();
  expect((await figure(2)).getByText("Render failed. The engine could not render this output.")).toBeVisible();
  expect(
    (await figure(3)).getByText("Evaluation failed. The image was rendered but could not be scored."),
  ).toBeVisible();
  expect(
    (await figure(4)).getByText("Evaluation failed. The output could not be scored and no image was kept."),
  ).toBeVisible();
  expect((await figure(5)).getByText("Missing. The engine produced no output for this slot.")).toBeVisible();
  expect((await figure(6)).queryByText(/Low score|failed|Missing/)).toBeNull();
});

test("an evaluation failure with an image keeps the image, and a slot without one shows no image and no score", async () => {
  renderResult(
    attempt([
      { ...base(1, "evaluation_failed_with_image"), image: available(1) },
      base(2, "evaluation_failed_without_image"),
      base(3, "render_failed"),
      base(4, "missing"),
    ]),
  );

  expect((await (await figure(1)).findByRole("img", { name: "Output 1" })).getAttribute("src")).toBe(imageUrl(1));
  for (const n of [2, 3, 4]) {
    const slot = await figure(n);
    expect(slot.queryByRole("img")).toBeNull();
    expect(slot.queryByText(/aesthetic/)).toBeNull();
  }
});

test("an image that has gone missing from the project shows as unavailable while the rest of the result opens", async () => {
  renderResult(
    attempt([scored(1, { kind: "unavailable" }), scored(2), { ...base(3, "evaluation_failed_with_image"), image: { kind: "unavailable" } }]),
  );

  const first = await figure(1);
  expect(first.getByText("Image unavailable")).toBeVisible();
  expect(first.queryByRole("img")).toBeNull();
  expect(first.getByText("aesthetic: 0.25")).toBeVisible();
  expect((await figure(2)).getByRole("img", { name: "Output 2" }).getAttribute("src")).toBe(imageUrl(2));
  const third = await figure(3);
  expect(third.getByText("Image unavailable")).toBeVisible();
  expect(third.getByText("Evaluation failed. The image was rendered but could not be scored.")).toBeVisible();
  expect(screen.getByText("Does not qualify")).toBeVisible();
});

test("a run that produced no usable output says so and shows every declared slot as missing", async () => {
  renderResult(attempt([base(1, "missing"), base(2, "missing")]));

  expect(await screen.findByText("The run ended without producing any usable output.")).toBeVisible();
  for (const n of [1, 2]) {
    expect((await figure(n)).getByText("Missing. The engine produced no output for this slot.")).toBeVisible();
  }
  expect(screen.getByText("Does not qualify")).toBeVisible();
});

test("a result with at least one produced slot does not claim the run produced nothing", async () => {
  renderResult(attempt([scored(1), base(2, "missing")]));

  await figure(2);
  expect(screen.queryByText("The run ended without producing any usable output.")).toBeNull();
});
