import { editRows, expectPicture, openDiff, openThroughChooser, selectExperiment, slotLabel } from "./recorded";
import { type Recorded, expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * The selected experiment beside its comparison base. The project is the recorded-comparison scenario of
 * `tests/recorded_support.py`: real Git with the producer's source layout (`surfaces/sampler.yaml`, `template.json`), real
 * pictures, and the records the installed `clo` read commands report, served by the stand-in `clo` first on the studio's
 * `PATH`. The target is read through the application only; the one write is the scenario's own `advance`.
 *
 *   baseline (measured score 0.5, steps 20, cfg 7.0)
 *   A  exp-001  eligible, from the baseline            steps 20 -> 12 (two retained outputs)
 *   B  exp-002  measured, NOT eligible, from A         cfg 7.0 -> 3.0 on top of A
 *   C  exp-003  eligible, measured from A, Git parent B  steps 12 -> 7 on A's tree (primary 0, attempt-002 beside a stale attempt-001)
 *   D  exp-004  not eligible, from C, no hypothesis or lesson
 *   E  exp-005  eligible, no measured parent stated
 *   F  exp-006  abandoned, from A, no edit
 *   later run   exp-001 (no baseline, no measured parent, steps 22, its own picture)
 */

const SCORE = "score";

const commit = (target: Recorded, experiment: string) => target.commits[experiment]!;

test("an earlier experiment keeps its base, images and edits when its run advances and the page reloads with a cold cache", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse", { slots: "two" });
  const older = commit(target, "exp-001");
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-001", older);
  const selectedUrl = page.url();
  const main = page.getByRole("main");

  async function expectEarlierComparison(): Promise<void> {
    // The selection and the subject a message would carry: the run's branch and the full commit chosen.
    await expect(main.getByText(older, { exact: true })).toBeVisible();
    const subject = main.getByRole("region", { name: "Message subject", exact: true });
    await expect(subject).toContainText(target.branch);
    await expect(subject).toContainText(older);

    // Both sides' images: the selected record's two slots, in the Outputs list, and the run baseline's single picture.
    const selected = main.getByRole("region", { name: "Selected images", exact: true });
    const outputs = selected.getByRole("list", { name: "Outputs" });
    await expect(outputs.getByRole("listitem")).toHaveCount(target.slots.length);
    for (const [position, slot] of target.slots.entries()) {
      const item = outputs.getByRole("listitem").nth(position);
      await expect(item).toContainText(slotLabel(slot));
      await expectPicture(page, item.getByRole("img"), slot.image);
    }
    const base = main.getByRole("region", { name: "Base images", exact: true });
    await expect(base).toContainText("Measured parent");
    await expect(base).toContainText("Recorded by Optimus");
    await expect(base).not.toContainText("Basis:");
    await expect(base).toContainText("Run baseline");
    await expect(base).toContainText(`Commit ${commit(target, "baseline")}`);
    await expectPicture(page, base.getByRole("img", { name: "Base image of the run baseline" }), target.baselineImage);

    // The edits between those two revisions only, and the same diff text behind them.
    const summary = main.getByRole("region", { name: "Edit summary", exact: true });
    expect(await editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "12"]]);
    const diff = main.getByRole("region", { name: "Source diff", exact: true });
    await openDiff(diff);
    await expect(diff.getByLabel("Unified diff text")).toContainText("+  steps: 12");
    await expect(diff.getByLabel("Unified diff text")).not.toContainText("steps: 7");

    // Measures keep their names with both sides, and checks and evidence are shown as recorded.
    const measures = main.getByRole("region", { name: "Measures", exact: true });
    const measure = measures.getByRole("row", { name: new RegExp(SCORE) });
    await expect(measure.getByRole("rowheader")).toHaveText(SCORE);
    await expect(measure.getByRole("cell")).toHaveText(["0.7", "0.5"]);
    await expect(measures.getByRole("row", { name: /latency/ }).getByRole("cell")).toHaveText(["5", "9"]);
    const checks = main.getByRole("region", { name: "Checks", exact: true });
    await expect(checks).toContainText("passed");
    await expect(checks).toContainText("safety");
    await expect(checks).toContainText("No evidence reference is recorded.");
  }

  await expectEarlierComparison();

  // The branch advances by one real commit and the page reloads, so the viewer's cache is empty.
  const advanced = studio.advance(target);
  await page.reload();

  await expect(page).toHaveURL(selectedUrl);
  await expectEarlierComparison();
  await expect(main.getByText(advanced.commit, { exact: true })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).not.toContainText(advanced.commit);
});

test("an explicit base changes the summary and diff and leaves the selection and message subject alone", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse", { slots: "two" });
  const [baseline, a, b, c] = ["baseline", "exp-001", "exp-002", "exp-003"].map((name) => commit(target, name)) as [string, string, string, string];
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-003", c);
  const selectedUrl = page.url();
  const main = page.getByRole("main");
  const subject = main.getByRole("region", { name: "Message subject", exact: true });
  const summary = main.getByRole("region", { name: "Edit summary", exact: true });
  const diff = main.getByRole("region", { name: "Source diff", exact: true });
  const base = main.getByRole("region", { name: "Base images", exact: true });
  const selectedPicture = main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-003" });

  // C's measured parent is A, as the record states, although its Git parent is B: A in full and exactly A -> C, without B's edit.
  await expect(base).toContainText("Measured parent");
  await expect(base).toContainText("exp-001");
  await expect(base).toContainText("Recorded by Optimus");
  await expect(base).toContainText(`Commit ${a}`);
  await expect(base).not.toContainText("exp-002");
  expect(await editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "12", "7"]]);
  await expect(base.getByRole("list", { name: "Base slots" }).getByRole("listitem")).toHaveCount(target.slots.length);

  // The user picks the run's baseline: its own run's records are offered first, then the other run's.
  const picker = main.getByRole("combobox", { name: "Compare with" });
  const groups = await picker.locator("optgroup").evaluateAll((elements) => elements.map((element) => (element as HTMLOptGroupElement).label));
  expect(groups).toEqual([target.branch, target.later.branch]);
  await picker.selectOption(baseline);

  await expect(base).toContainText("Selected base");
  await expect(base).toContainText("Run baseline");
  await expect(base).not.toContainText("Basis:");
  await expect(base).not.toContainText("Recorded by Optimus");
  await expectPicture(page, base.getByRole("img", { name: "Base image of the run baseline" }), target.baselineImage);
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "7"]]);
  await openDiff(diff);
  await expect(diff.getByLabel("Unified diff text")).toContainText("-  steps: 20");
  await expect(diff.getByLabel("Unified diff text")).toContainText("+  steps: 7");

  // Selection and subject did not move, and the selected record keeps its own picture. The path stays the selection's and the
  // chosen base is the whole query.
  await expect(page).toHaveURL(`${selectedUrl}?base=${baseline}`);
  expect(new URL(page.url()).pathname).toBe(new URL(selectedUrl).pathname);
  await expect(subject).toContainText(target.branch);
  await expect(subject).toContainText(c);
  await expectPicture(page, selectedPicture, target.images["exp-003"]!);

  // The explicit base is in the address: a cold reload opens it again, and back and forward restore each choice.
  await page.reload();
  await expect(page).toHaveURL(`${selectedUrl}?base=${baseline}`);
  await expect(base).toContainText("Selected base");
  await expect(base).toContainText("Run baseline");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "7"]]);
  await expect(subject).toContainText(c);

  await page.goBack();
  await expect(page).toHaveURL(selectedUrl);
  await expect(base).toContainText("Measured parent");
  await expect(picker).toHaveValue("");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "12", "7"]]);
  await expect(subject).toContainText(c);

  await page.goForward();
  await expect(page).toHaveURL(`${selectedUrl}?base=${baseline}`);
  await expect(base).toContainText("Selected base");
  await expect(picker).toHaveValue(baseline);
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "7"]]);
  await expect(subject).toContainText(c);

  // An explicit comparison with B, the record the producer's chronology puts before C: that is B's edit undone as well as C's.
  await picker.selectOption(b);
  await expect(base).toContainText("Selected base");
  await expect(base).toContainText("exp-002");
  await expect(base).not.toContainText("Recorded by Optimus");
  await expect(base).toContainText(`Commit ${b}`);
  await expectPicture(page, base.getByRole("img", { name: "Base image of exp-002" }), target.images["exp-002"]!);
  await expect.poll(() => editRows(summary)).toEqual([
    ["3", "KSampler", "cfg", "changed", "3", "7"],
    ["3", "KSampler", "steps", "changed", "12", "7"],
  ]);
  await openDiff(diff);
  await expect(diff.getByLabel("Unified diff text")).toContainText("-  cfg: 3.0");
  await expect(diff.getByLabel("Unified diff text")).toContainText("+  cfg: 7.0");
  await expect(page).toHaveURL(`${selectedUrl}?base=${b}`);
  await expect(subject).toContainText(c);
  await expectPicture(page, selectedPicture, target.images["exp-003"]!);

  // A base from the other run is allowed, and its measures are not presented as on a shared scale.
  await picker.selectOption(target.later.commit);
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "22", "7"]]);
  await expect(main.getByRole("region", { name: "Measures", exact: true })).toContainText("another run");
  await expect(base).toContainText(target.later.branch);
  await expectPicture(page, base.getByRole("img", { name: "Base image of exp-001" }), target.later.image);
  await expect(page).toHaveURL(`${selectedUrl}?base=${target.later.commit}`);
  expect(new URL(page.url()).pathname).toBe(new URL(selectedUrl).pathname);
  await expect(subject).toContainText(c);

  // Back to the automatic base.
  await picker.selectOption({ label: "Measured parent (automatic)" });
  await expect(page).toHaveURL(selectedUrl);
  await expect(base).toContainText("Measured parent");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "12", "7"]]);
});

test("B, measured but not eligible between A and C, can be selected and shows its measures, its failed check and its own edit", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse");
  const [a, b] = ["exp-001", "exp-002"].map((name) => commit(target, name)) as [string, string];
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-002", b);
  const main = page.getByRole("main");

  // Outcome and eligibility are separate statements: B was measured, and it is not eligible.
  const header = main.getByRole("region", { name: "exp-002", exact: true });
  await expect(header.getByText("measured", { exact: true })).toBeVisible();
  await expect(header.getByText("not eligible", { exact: true })).toBeVisible();
  await expect(main.getByRole("region", { name: "Hypothesis", exact: true })).toContainText("hypothesis B");
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).toContainText(b);
  const metrics = main.getByRole("region", { name: "Metrics", exact: true });
  await expect(metrics.getByRole("row", { name: new RegExp(SCORE) }).getByRole("cell")).toHaveText(["0.7", "0.9"]);
  await expect(metrics.getByRole("row", { name: /latency/ }).getByRole("cell")).toHaveText(["5", "3"]);
  await expectPicture(page, main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-002" }), target.images["exp-002"]!);

  // It is compared with A, from which it was measured, and shows only its own edit; the reason it is not eligible is a failed check.
  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("Measured parent");
  await expect(base).toContainText("exp-001");
  await expect(base).toContainText(`Commit ${a}`);
  expect(await editRows(main.getByRole("region", { name: "Edit summary", exact: true }))).toEqual([["3", "KSampler", "cfg", "changed", "7", "3"]]);
  const measures = main.getByRole("region", { name: "Measures", exact: true });
  await expect(measures.getByRole("row", { name: new RegExp(SCORE) }).getByRole("cell")).toHaveText(["0.9", "0.7"]);
  const checks = main.getByRole("region", { name: "Checks", exact: true });
  await expect(checks).toContainText("failed");
  await expect(checks).toContainText("safety");

  // In the picker B's neighbours are A before it and C after it, in the order the CLI lists them.
  const options = await main.getByRole("combobox", { name: "Compare with" }).locator("optgroup").first().locator("option").allTextContents();
  expect(options).toEqual(["Run baseline", "exp-001 · measured", "exp-003 · measured", "exp-004 · measured", "exp-005 · measured", "exp-006 · abandoned"]);
});

test("C, repaired by a later attempt, shows the attempt its record names, a zero primary, and exactly the change from A", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse");
  const [a, c] = ["exp-001", "exp-003"].map((name) => commit(target, name)) as [string, string];
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-003", c);
  const main = page.getByRole("main");

  // The picture is the recorded attempt's, and never the earlier attempt beside it.
  const picture = main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-003" });
  await expectPicture(page, picture, target.images["exp-003"]!);
  expect(target.images["exp-003"]!.equals(target.staleImage)).toBe(false);
  await expect(main.getByRole("region", { name: "Checks", exact: true })).toContainText("Evidence reference: clo/output/run-hist/exp-003/attempt-002/render.png");

  // A zero primary is a measured value, not an absence.
  const metrics = main.getByRole("region", { name: "Metrics", exact: true });
  await expect(metrics.getByRole("row", { name: new RegExp(SCORE) }).getByRole("cell")).toHaveText(["0.7", "0"]);
  await expect(main.getByRole("region", { name: "Measures", exact: true }).getByRole("row", { name: new RegExp(SCORE) }).getByRole("cell")).toHaveText(["0", "0.7"]);

  // A in full, and A -> C without B's edit.
  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText(`Commit ${a}`);
  expect(await editRows(main.getByRole("region", { name: "Edit summary", exact: true }))).toEqual([["3", "KSampler", "steps", "changed", "12", "7"]]);
  const diff = main.getByRole("region", { name: "Source diff", exact: true });
  await diff.getByRole("button", { name: "Show the unified diff" }).click();
  await expect(diff.getByLabel("Unified diff text")).toContainText("+  steps: 7");
  await expect(diff.getByLabel("Unified diff text")).not.toContainText("cfg: 3.0");
});

test("a record with no measured parent explains it and still shows its images and measures", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse");
  const [d, e] = ["exp-004", "exp-005"].map((name) => commit(target, name)) as [string, string];
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-005", e);
  const main = page.getByRole("main");

  // The preceding commit is D, but the record does not state it as its measured parent, so nothing stands in for the base.
  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("could not be resolved");
  await expect(base).not.toContainText("exp-004");
  await expect(base.getByRole("img")).toHaveCount(0);
  // The missing base is not an empty diff: no edits are claimed and the reason is the missing base.
  const summary = main.getByRole("region", { name: "Edit summary", exact: true });
  await expect(summary).toContainText("no comparison base");
  await expect(summary).not.toContainText("No workflow edits");
  await expect(main.getByRole("region", { name: "Source diff", exact: true })).toContainText("no comparison base");

  await expectPicture(page, main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-005" }), target.images["exp-005"]!);
  const measure = main.getByRole("region", { name: "Measures", exact: true }).getByRole("row", { name: new RegExp(SCORE) });
  await expect(measure).toContainText("0.1");
  await expect(measure).toContainText("not measured");

  // The user can still choose any recorded base for it.
  await main.getByRole("combobox", { name: "Compare with" }).selectOption(d);
  await expect(base).toContainText("Selected base");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "8", "9"]]);
});

test("a base that no longer resolves is shown as absent and nothing stands in for it", async ({ page, studio }) => {
  const target = studio.recorded("lighthouse");
  const c = commit(target, "exp-003");
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-003", c);
  const selectedUrl = page.url();
  const main = page.getByRole("main");

  await page.goto(`${selectedUrl}?base=${"9".repeat(40)}`);

  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("The chosen base is not available");
  await expect(base).not.toContainText("Measured parent");
  await expect(base.getByRole("img")).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Edit summary", exact: true })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Measures", exact: true })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).toContainText(c);
  await expectPicture(page, main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-003" }), target.images["exp-003"]!);

  // Choosing a recorded base from the same page replaces the absence with that base.
  await main.getByRole("combobox", { name: "Compare with" }).selectOption(commit(target, "baseline"));
  await expect(base).toContainText("Selected base");
  await expect(base).not.toContainText("The chosen base is not available");
});

test("at 1440 by 1200 the images, summary and diff share the main region and the comparison is saved as a screenshot", async ({ page, studio }, testInfo) => {
  const target = studio.recorded("lighthouse", { slots: "two" });
  const c = commit(target, "exp-003");
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-003", c);
  const main = page.getByRole("main");
  const comparison = main.getByRole("region", { name: "Comparison", exact: true });
  await expect(comparison.getByRole("img", { name: "Output of exp-003" })).toBeVisible();
  await expectPicture(page, comparison.getByRole("list", { name: "Base slots" }).getByRole("img").first(), target.slots[0]!.image);
  await comparison.getByRole("button", { name: "Show the unified diff" }).click();
  await expect(comparison.getByLabel("Unified diff text")).toBeVisible();

  const mainBox = (await main.boundingBox())!;
  const boxes: Record<string, { x: number; y: number; width: number; height: number }> = {};
  for (const name of ["Selected images", "Base images", "Edit summary", "Source diff", "Measures", "Checks"]) {
    const box = await comparison.getByRole("region", { name, exact: true }).boundingBox();
    expect(box, `${name} has a bounding box`).not.toBeNull();
    expect(box!.width).toBeGreaterThan(0);
    expect(box!.height).toBeGreaterThan(0);
    boxes[name] = box!;
  }
  // Not one narrow stack: the summary keeps a fixed fraction of the main region, and the two sides of the images sit beside each other.
  expect(boxes["Edit summary"]!.width).toBeGreaterThanOrEqual(mainBox.width * 0.3);
  expect(boxes["Source diff"]!.width).toBeGreaterThanOrEqual(mainBox.width * 0.3);
  expect(boxes["Base images"]!.x).toBeGreaterThan(boxes["Selected images"]!.x);
  expect(Math.abs(boxes["Base images"]!.y - boxes["Selected images"]!.y)).toBeLessThan(40);

  // Thumbnails are figure-sized, not clipped or stacked tall: each picture is at most 256 wide and 260 high, whole in its region,
  // and a record's slots sit side by side.
  const pictures = [comparison.getByRole("img", { name: "Output of exp-003" }), comparison.getByRole("list", { name: "Base slots" }).getByRole("img").first()];
  for (const [position, picture] of pictures.entries()) {
    const box = (await picture.boundingBox())!;
    expect(box.width, `picture ${position} width`).toBeLessThanOrEqual(257);
    expect(box.height, `picture ${position} height`).toBeLessThanOrEqual(260);
  }
  const slots = comparison.getByRole("list", { name: "Base slots" }).getByRole("listitem");
  await expect(slots).toHaveCount(target.slots.length);
  const first = (await slots.nth(0).boundingBox())!;
  const second = (await slots.nth(1).boundingBox())!;
  expect(second.x).toBeGreaterThan(first.x);
  expect(Math.abs(second.y - first.y)).toBeLessThan(20);

  // The viewport holds the whole reading: summary, expanded diff text, measures and checks all start and the summary ends inside it.
  const viewport = page.viewportSize()!;
  expect(viewport).toEqual({ width: 1440, height: 1200 });
  const diffText = (await comparison.getByLabel("Unified diff text").boundingBox())!;
  for (const [name, box] of Object.entries({ "Edit summary": boxes["Edit summary"]!, "Unified diff text": diffText, Measures: boxes["Measures"]!, Checks: boxes["Checks"]! })) {
    expect(box.y, `${name} starts in the viewport`).toBeGreaterThanOrEqual(0);
    expect(box.y + Math.min(box.height, 80), `${name} is readable in the viewport`).toBeLessThanOrEqual(viewport.height);
    expect(box.x + box.width, `${name} fits the width`).toBeLessThanOrEqual(viewport.width);
  }
  expect(boxes["Edit summary"]!.y + boxes["Edit summary"]!.height).toBeLessThanOrEqual(viewport.height);
  await expect(comparison.getByLabel("Unified diff text")).toContainText("+  steps: 7");

  // The picker's visible label sits above its default value instead of under it.
  const pickerLabel = (await comparison.locator("label", { hasText: "Compare with" }).boundingBox())!;
  const picker = (await comparison.getByRole("combobox", { name: "Compare with" }).boundingBox())!;
  expect(pickerLabel.y + pickerLabel.height, "the picker label ends above the default value's centre").toBeLessThan(picker.y + picker.height / 2);
  await expect(comparison.getByRole("combobox", { name: "Compare with" })).toHaveValue("");

  // The whole viewport, animations off, after the diff is expanded and visible.
  const path = testInfo.outputPath("comparison.png");
  await page.screenshot({ path, animations: "disabled" });
  await testInfo.attach("comparison", { path, contentType: "image/png" });
});

test("an abandoned record with a retained image is compared like any other and its unchanged tree reads as an empty diff", async ({ page, studio }) => {
  // F is abandoned and not eligible, made on A's tree without an edit, measured from A, with one retained picture of its own.
  const target = studio.recorded("lighthouse", { abandonedMedia: true });
  const [a, f] = ["exp-001", "exp-006"].map((name) => commit(target, name)) as [string, string];
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, target.branch, "exp-006", f);
  const main = page.getByRole("main");

  // What the record itself states stays: the abandonment, its reason, that it is not eligible, and the subject a message would carry.
  await expect(main.getByText("Abandoned", { exact: true })).toBeVisible();
  await expect(main.getByText("Reason: no viable change")).toBeVisible();
  await expect(main.getByText("not eligible", { exact: true }).first()).toBeVisible();
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).toContainText(f);

  // Its retained image is inspectable, and the same comparison controls and base sit beside it.
  const comparison = main.getByRole("region", { name: "Comparison", exact: true });
  await expect(comparison.getByRole("combobox", { name: "Compare with" })).toBeVisible();
  await expectPicture(page, comparison.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-006" }), target.images["exp-006"]!);
  const base = comparison.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("Measured parent");
  await expect(base).toContainText("Recorded by Optimus");
  await expect(base).toContainText(`Commit ${a}`);

  // The tree is A's own, so the known diff is empty and no edits are listed.
  await expect(comparison.getByRole("region", { name: "Edit summary", exact: true })).toContainText("No workflow edits");
  const diff = comparison.getByRole("region", { name: "Source diff", exact: true });
  await expect(diff).toContainText("The diff is empty");
  await expect(diff.getByRole("button", { name: "Show the unified diff" })).toHaveCount(0);
});
