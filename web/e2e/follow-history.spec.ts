import { type Page } from "@playwright/test";
import { editRows, git, imageBytes, openThroughChooser, selectExperiment, slotLabel, snapshot } from "./recorded";
import { expect, PIXEL_PNG, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * An earlier experiment and its message subject stay put while the run's branch advances and the page reloads with a cold
 * viewer cache. The project is the recorded-comparison scenario of `tests/recorded_support.py`: real Git, real pictures and
 * the records the installed `clo` read commands report, served by the stand-in `clo` that the studio finds first on its
 * `PATH`. The studio reads nothing else about a run, and no spec builds a commit message. The target is read through the
 * application only; the one write is the scenario's own `advance`, a commit on the run's branch made with Git plumbing so
 * the target's checkout stays as the viewer found it.
 */

const SCORE = "score";

/** The explanation is shown and nothing that sends, references or approves is offered. */
async function expectReadOnly(page: Page): Promise<void> {
  await expect(page.getByRole("status", { name: "Read-only project" })).toContainText("read-only");
  await expect(page.getByRole("textbox", { name: "Message" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Send" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "References" })).toHaveCount(0);
  await expect(page.getByLabel("Reference image")).toHaveCount(0);
}

test("an earlier experiment, its image and its message subject stay selected when the run advances and the page reloads", async ({ page, studio }, testInfo) => {
  const target = studio.recorded("lighthouse", { slots: "two", baselineEvidence: "file" });
  const untouched = snapshot(target.path);
  const sent: string[] = [];
  const refused: string[] = [];
  page.on("request", (request) => sent.push(`${request.method()} ${new URL(request.url()).pathname}`));
  page.on("response", (response) => response.status() === 409 && refused.push(new URL(response.url()).pathname));
  await openThroughChooser(page, studio.url, target.path);
  // The markerless target is an external one: read-only from the first paint, with no Studio work.
  await expectReadOnly(page);

  // Two runs with one long prefix stay apart in the sidebar at this width: each shows its own suffix, and its link is named by the whole branch.
  const sidebar = page.getByRole("navigation", { name: "Project sidebar" });
  const runs = sidebar.getByRole("list", { name: "Runs" });
  await expect(runs.getByRole("link")).toHaveCount(2);
  // The first open invites choosing a recorded run, and the screenshot is taken only once the runs have loaded.
  await expect(page.getByRole("main").getByText(/choose a recorded run/i)).toBeVisible();
  await expect(sidebar.getByRole("link", { name: "Integration" })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath("external.png") });
  const suffixes: string[] = [];
  for (const [branch, run] of [[target.branch, target.run], [target.later.branch, target.later.run]] as const) {
    const link = runs.getByRole("link", { name: branch, exact: true });
    await expect(link).toHaveAccessibleName(branch);
    const suffix = link.getByText(run, { exact: true });
    await expect(suffix).toBeVisible();
    const box = (await suffix.boundingBox())!;
    const frame = (await link.boundingBox())!;
    expect(box.width).toBeGreaterThan(0);
    expect(box.x).toBeGreaterThanOrEqual(frame.x);
    expect(box.x + box.width).toBeLessThanOrEqual(frame.x + frame.width + 1);
    suffixes.push((await suffix.textContent()) ?? "");
  }
  expect(new Set(suffixes).size).toBe(2);

  // The earlier run's baseline is measured; the later run recorded none.
  await runs.getByRole("link", { name: target.later.branch, exact: true }).click();
  const main = page.getByRole("main");
  const unmeasured = main.getByRole("region", { name: "Baseline" });
  await expect(unmeasured).toContainText("records no baseline");
  await expect(unmeasured.getByRole("link")).toHaveCount(0);
  await expect(unmeasured).not.toContainText(SCORE);

  await runs.getByRole("link", { name: target.branch, exact: true }).click();
  const baseline = main.getByRole("region", { name: "Baseline" });
  await expect(baseline).toContainText("Measured baseline");
  await expect(baseline).toContainText(`${SCORE}: 0.5`);
  await baseline.getByRole("link", { name: "Open the baseline" }).click();
  await expect(page).toHaveURL(/\/runs\/[^/]+\/baseline$/);
  await expect(main.getByText(target.commits["baseline"]!)).toBeVisible();
  // The baseline's evidence names the picture inside its attempt directory, and the manifest above it gives the picture.
  const baselineImage = main.getByRole("img", { name: "Output of the baseline" });
  await expect(baselineImage).toBeVisible();
  expect((await imageBytes(page, (await baselineImage.getAttribute("src"))!)).equals(target.baselineImage)).toBe(true);

  // Every experiment is listed in the order the CLI reports, each with its outcome and its eligibility as separate statements:
  // B is measured and not eligible, and sits between A and C.
  await main.getByRole("link", { name: "Back to the run" }).click();
  const experiments = main.getByRole("list", { name: "Experiments" });
  const listed: [string, string, string][] = [
    ["exp-001", "measured", "eligible"],
    ["exp-002", "measured", "not eligible"],
    ["exp-003", "measured", "eligible"],
    ["exp-004", "measured", "not eligible"],
    ["exp-005", "measured", "eligible"],
    ["exp-006", "abandoned", "not eligible"],
  ];
  await expect(experiments.getByRole("listitem")).toHaveCount(listed.length);
  for (const [position, [experiment, outcome, eligibility]] of listed.entries()) {
    const item = experiments.getByRole("listitem").nth(position);
    await expect(item).toContainText(experiment);
    await expect(item.getByText(outcome, { exact: true })).toBeVisible();
    await expect(item.getByText(eligibility, { exact: true })).toBeVisible();
  }

  // An abandoned record states its reason, and its missing media are explained separately.
  const runPath = new URL(page.url()).pathname;
  await page.goto(new URL(`${runPath}/experiments/${target.commits["exp-006"]}`, page.url()).toString());
  await expect(main.getByText("Abandoned", { exact: true })).toBeVisible();
  await expect(main.getByText("Reason: no viable change")).toBeVisible();
  await expect(main.getByText("not eligible", { exact: true }).first()).toBeVisible();
  await expect(main.getByRole("region", { name: "Hypothesis", exact: true })).toContainText("hypothesis F");
  await expect(main.getByRole("region", { name: "Lesson", exact: true })).toContainText("No lesson recorded");
  // Only the selected record's own region holds no image; the base beside it is identified and distinct.
  await expect(main.getByRole("region", { name: "Selected images" }).getByRole("img")).toHaveCount(0);
  const abandonedBase = main.getByRole("region", { name: "Base images" });
  await expect(abandonedBase).toContainText("Comparison base");
  await expect(abandonedBase.getByRole("img").first()).toBeVisible();
  await expect(main.getByRole("region", { name: "Message subject" })).toContainText(target.commits["exp-006"]!);

  // Open the earlier experiment through the run's list.
  await main.getByRole("link", { name: "Back to the run" }).click();
  await main.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /exp-001/ }).click();
  const earlier = target.commits["exp-001"]!;
  await expect(page).toHaveURL(new RegExp(`/runs/[^/]+/experiments/${earlier}$`));
  const selectedUrl = page.url();
  await expect(main.getByText(earlier, { exact: true })).toBeVisible();
  const subject = main.getByRole("region", { name: "Message subject" });
  await expect(subject).toContainText(target.branch);
  await expect(subject).toContainText(earlier);
  // The record's own narrative and both complete metric sets, not anything read from a commit message.
  await expect(main.getByRole("region", { name: "Hypothesis", exact: true })).toContainText("hypothesis A");
  await expect(main.getByRole("region", { name: "Lesson", exact: true })).toContainText("lesson A");
  const metric = main.getByRole("region", { name: "Metrics", exact: true }).getByRole("row", { name: new RegExp(SCORE) });
  await expect(metric.getByRole("cell")).toHaveText(["0.5", "0.7"]);
  const outputs = main.getByRole("list", { name: "Outputs" });
  await expect(outputs.getByRole("listitem")).toHaveCount(target.slots.length);
  const before: string[] = [];
  for (const [position, slot] of target.slots.entries()) {
    const image = outputs.getByRole("listitem").nth(position).getByRole("img");
    await expect(image).toHaveAccessibleName(new RegExp(`^${slotLabel(slot)}`));
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
    const source = (await image.getAttribute("src"))!;
    expect((await imageBytes(page, source)).equals(slot.image)).toBe(true);
    before.push(source);
  }

  await expectReadOnly(page);
  // Browsing through the application changed nothing in the target.
  expect(snapshot(target.path)).toBe(untouched);

  // The branch advances by one real commit and the page reloads, so the viewer's cache is empty.
  const advanced = studio.advance(target);
  const advancedSnapshot = snapshot(target.path);
  expect(git(target.path, "rev-parse", target.branch)).toBe(advanced.commit);
  await page.reload();

  // The same experiment, commit, subject and pictures, and not the new tip.
  await expect(page).toHaveURL(selectedUrl);
  await expect(main.getByText(earlier, { exact: true })).toBeVisible();
  await expect(main.getByText(advanced.commit, { exact: true })).toHaveCount(0);
  const subjectAfter = main.getByRole("region", { name: "Message subject" });
  await expect(subjectAfter).toContainText(target.branch);
  await expect(subjectAfter).toContainText(earlier);
  await expect(subjectAfter).not.toContainText(advanced.commit);
  const outputsAfter = main.getByRole("list", { name: "Outputs" });
  await expect(outputsAfter.getByRole("listitem")).toHaveCount(target.slots.length);
  for (const [position, slot] of target.slots.entries()) {
    const item = outputsAfter.getByRole("listitem").nth(position);
    await expect(item).toContainText(slotLabel(slot));
    const image = item.getByRole("img");
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
    const source = (await image.getAttribute("src"))!;
    expect(source).toBe(before[position]);
    expect((await imageBytes(page, source)).equals(slot.image)).toBe(true);
  }
  await expect(sidebar.getByRole("link", { name: target.branch, exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("selection.png") });

  // The run's list shows the new entry and still leads to the same earlier record.
  await main.getByRole("link", { name: "Back to the run" }).click();
  const experimentsAfter = main.getByRole("list", { name: "Experiments" });
  await expect(experimentsAfter.getByRole("listitem")).toHaveCount(listed.length + 1);
  await expect(experimentsAfter.getByRole("link", { name: /exp-007/ })).toHaveAttribute("href", new RegExp(`/experiments/${advanced.commit}$`));
  await expect(experimentsAfter.getByRole("link", { name: /exp-001/ })).toHaveAttribute("href", new RegExp(`/experiments/${earlier}$`));
  await expect(main.getByRole("region", { name: "Baseline" })).toContainText(`${SCORE}: 0.5`);

  // A restart reopens the same read-only workspace, and Studio-only direct links cannot re-enable an action.
  await studio.restart();
  for (const address of [selectedUrl, new URL("/integration", selectedUrl).toString(), new URL("/forks/fork-1", selectedUrl).toString()]) {
    await page.goto(address);
    await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
    await expectReadOnly(page);
  }
  await page.goto(selectedUrl);
  await expect(main.getByRole("region", { name: "Message subject" })).toContainText(earlier);
  expect(snapshot(target.path)).toBe(advancedSnapshot);
  // Nothing but opening the project was written, no event stream or Studio-only read was started, and the studio refused nothing.
  expect(sent.filter((line) => !line.startsWith("GET ") && line !== "POST /api/projects/open")).toEqual([]);
  expect(sent.filter((line) => line.includes("/api/project/events"))).toEqual([]);
  expect(refused).toEqual([]);
});

test("a marked project holding the same runs keeps its message box and attaches a reference", async ({ page, studio }) => {
  const target = studio.recorded("marked", { marked: true });
  await openThroughChooser(page, studio.url, target.path);

  await expect(page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" }).getByRole("link")).toHaveCount(2);
  await expect(page.getByRole("status", { name: "Read-only project" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Message" })).toBeVisible();
  const references = page.getByRole("region", { name: "References" });
  await references.getByLabel("Reference image").setInputFiles({ name: "control.png", mimeType: "image/png", buffer: PIXEL_PNG });
  await references.getByRole("textbox", { name: "Purpose" }).fill("control outline");
  await references.getByRole("button", { name: "Attach reference" }).click();
  await expect(references.getByRole("listitem").getByText("control outline", { exact: true })).toBeVisible();
});

test("a clone without media keeps the runs, history and comparison, explains the missing pictures and leaves both repositories untouched", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse");
  const clone = studio.clone(target, "clone");
  const targetBefore = snapshot(target.path);
  const cloneBefore = snapshot(clone.path);
  await openThroughChooser(page, studio.url, clone.path);

  // The clone holds the run only as a remote-tracking branch, which the CLI lists under its remote name.
  const runs = page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" });
  await expect(runs.getByRole("link")).toHaveCount(2);
  const commit = target.commits["exp-003"]!;
  await selectExperiment(page, clone.branch, "exp-003", commit);
  const main = page.getByRole("main");

  // History and measures survive without media, and the missing pictures are explained instead of replaced.
  await expect(main.getByRole("region", { name: "Message subject" })).toContainText(commit);
  const selected = main.getByRole("region", { name: "Selected images", exact: true });
  await expect(selected.getByRole("img")).toHaveCount(0);
  await expect
    .poll(async () => ((await selected.textContent()) ?? "").replace(`Selected · exp-003 · ${commit.slice(0, 12)}`, "").trim().length)
    .toBeGreaterThan(0);
  const metric = main.getByRole("region", { name: "Metrics", exact: true }).getByRole("row", { name: new RegExp(SCORE) });
  await expect(metric.getByRole("cell")).toHaveText(["0.7", "0"]);

  // The comparison still names A in full and shows exactly C's edit, from the clone's own Git.
  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("Measured parent");
  await expect(base).toContainText(`Commit ${target.commits["exp-001"]}`);
  await expect(base.getByRole("img")).toHaveCount(0);
  const summary = main.getByRole("region", { name: "Edit summary", exact: true });
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "12", "7"]]);
  const diff = main.getByRole("region", { name: "Source diff", exact: true });
  await diff.getByRole("button", { name: "Show the unified diff" }).click();
  await expect(diff.getByLabel("Unified diff text")).toContainText("+  steps: 7");

  expect(snapshot(clone.path)).toBe(cloneBefore);
  expect(snapshot(target.path)).toBe(targetBefore);
});
