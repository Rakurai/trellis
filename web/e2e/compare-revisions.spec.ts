import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { deflateSync } from "node:zlib";
import { type Locator, type Page } from "@playwright/test";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * Slice #252, task #254, S5: the selected experiment beside its comparison base. Authored by a worker that does not run
 * browsers; the independent reviewer's run is its first execution. Everything is built with real Git and PNGs in a directory the
 * test owns, with the producer's source layout (`surfaces/sampler.yaml` with a single-quoted node key and indented inputs, and
 * `template.json` mapping the node to its class and inputs). The target is read through the application only. The one write
 * is the test's own commit on a disposable branch, made with Git plumbing so the target's checkout stays as the viewer found it.
 * The helpers repeat those of `follow-history.spec.ts`, which stays as it was.
 *
 *   older run   baseline (measured 0.4) -> exp-001 (steps 21, two slots) -> exp-002 (steps 26)
 *   newer run   start (not measured)    -> exp-001 (steps 22, no measured parent) -> exp-002 (steps 27)
 */

const OLDER = "run-20261201-101500";
const NEWER = "run-20261203-094500";
const BRANCH_PREFIX = "clo/experiments/";
const METRIC = "weighted_blend";
const SIDE = 32;
const START_STEPS = 20;

const crcTable = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let bit = 0; bit < 8; bit++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(bytes: Buffer): number {
  let c = 0xffffffff;
  for (const byte of bytes) c = crcTable[(c ^ byte) & 0xff]! ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(kind: string, data: Buffer): Buffer {
  const body = Buffer.concat([Buffer.from(kind, "ascii"), data]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

/** A genuine RGB PNG whose pixels differ for every seed. */
function png(seed: string): Buffer {
  const [red, green, blue] = createHash("sha256").update(seed).digest();
  const rows: Buffer[] = [];
  for (let y = 0; y < SIDE; y++) {
    const row = Buffer.alloc(1 + SIDE * 3);
    for (let x = 0; x < SIDE; x++) {
      const stripe = (x + y) % 8 < 2;
      row[1 + x * 3] = stripe ? 255 - red! : red!;
      row[2 + x * 3] = stripe ? 255 - green! : green!;
      row[3 + x * 3] = stripe ? 255 - blue! : blue!;
    }
    rows.push(row);
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(SIDE, 0);
  header.writeUInt32BE(SIDE, 4);
  header.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", header),
    chunk("IDAT", deflateSync(Buffer.concat(rows))),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

const sha256 = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");

function git(directory: string, ...args: string[]): string {
  return execFileSync("git", ["-c", "user.name=CLO", "-c", "user.email=clo@local", ...args], { cwd: directory, encoding: "utf8" }).trim();
}

function write(path: string, content: string | Buffer): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content);
}

/** Output slots of one record: replica, node and output index. */
type Slot = { replica: number; node: string; index: number };
const slotLabel = (slot: Slot) => `Replica ${slot.replica} · node ${slot.node} · output ${slot.index}`;
const slotImage = (seed: string, slot: Slot) => png(`${seed}/${slot.replica}/${slot.node}/${slot.index}`);
const slotFile = (slot: Slot) => `outputs/replica-${slot.replica}/${slot.node}-${slot.index}/ComfyUI_00001_.png`;

/**
 * The record's directory under `clo/output`, claimed as a run directory: its name states the experiment id (`baseline` for a
 * baseline), and so do the manifest and every output identity. `seed` makes each record's pictures its own.
 */
function writeArtifacts(target: string, directory: string, stated: string, seed: string, slots: Slot[]): void {
  const root = join(target, "clo", "output", directory);
  const replicas = [...new Set(slots.map((slot) => slot.replica))].map((replica) => ({
    replica_index: replica,
    seeds: { "3": replica },
    outputs: slots
      .filter((slot) => slot.replica === replica)
      .map((slot) => ({
        identity: { run_id: stated, replica_index: slot.replica, node_id: slot.node, output_index: slot.index },
        status: "scored",
        file: slotFile(slot),
        sha256: sha256(slotImage(seed, slot)),
        decoded: true,
        width: SIDE,
        height: SIDE,
        scores: { [METRIC]: 0.5 },
        checks: [],
      })),
  }));
  for (const slot of slots) write(join(root, slotFile(slot)), slotImage(seed, slot));
  write(
    join(root, "status.json"),
    JSON.stringify({ layout_version: 1, run_id: stated, state: "complete", started_at: "2026-12-01T10:15:00+00:00", updated_at: "2026-12-01T10:16:00+00:00", failure: null }),
  );
  write(join(root, "logs.txt"), "");
  write(
    join(root, "manifest.json"),
    JSON.stringify(
      {
        layout_version: 1,
        run_id: stated,
        state: "complete",
        graph_sha256: "0".repeat(64),
        evaluator: { version: "test-1", kind: "stub" },
        replicas,
        aggregates: { [METRIC]: 0.5 },
        references: [],
        failure: null,
        prose: { note: "disposable" },
      },
      null,
      2,
    ),
  );
}

/** The producer's surface layout: the node as a single-quoted key and its inputs indented beneath. */
const surface = (steps: number) => `'3':\n  steps: ${steps}\n  cfg: 7.0\n  denoise: 1.0\n`;
const template = JSON.stringify(
  {
    "3": { class_type: "KSampler", inputs: { steps: START_STEPS, cfg: 7.0, denoise: 1.0 } },
    "4": { class_type: "CheckpointLoaderSimple", inputs: { ckpt_name: "model.safetensors" } },
  },
  null,
  2,
);

/** The run branch's tree with the surface file replaced, written through a private index so no checkout or index of the target moves. */
function treeWithSteps(target: string, parent: string, steps: number): string {
  const env = { ...process.env, GIT_INDEX_FILE: join(target, ".git", `compare-index-${process.pid}`) };
  const plumb = (args: string[], input?: string) =>
    execFileSync("git", args, { cwd: target, env, encoding: "utf8", input }).trim();
  try {
    plumb(["read-tree", parent]);
    const blob = plumb(["hash-object", "-w", "--stdin"], surface(steps));
    plumb(["update-index", "--add", "--cacheinfo", `100644,${blob},surfaces/sampler.yaml`]);
    return plumb(["write-tree"]);
  } finally {
    rmSync(env.GIT_INDEX_FILE, { force: true });
  }
}

/** A commit on the run's branch (or on `main` when the branch is new) made without a checkout; `steps` commits that surface. */
function commitOnBranch(target: string, run: string, message: string, steps?: number): string {
  const ref = `refs/heads/${BRANCH_PREFIX}${run}`;
  let base: string;
  try {
    base = git(target, "rev-parse", "--verify", "--quiet", `${ref}^{commit}`);
  } catch {
    base = git(target, "rev-parse", "main");
  }
  const tree = steps === undefined ? `${base}^{tree}` : treeWithSteps(target, base, steps);
  const commit = git(target, "commit-tree", tree, "-p", base, "-m", message);
  git(target, "update-ref", ref, commit);
  return commit;
}

function experimentMessage(run: string, experiment: string, after: number): string {
  const tail = [`CLO-Run: ${run}`, `CLO-Experiment: ${experiment}`, "CLO-Outcome: success"];
  return [
    `clo-exp: ${experiment} in ${run}`,
    "",
    "Hypothesis:\nMore steps.",
    "",
    [
      ...tail,
      "CLO-Constraint: no_text_artifacts=passed",
      `CLO-Evidence: evidence/${run}/${experiment}.json`,
      `CLO-Primary-Metric: ${METRIC}`,
      `CLO-Primary-Before: 0.0`,
      `CLO-Primary-After: ${after}`,
      "CLO-Schema: 1",
      `CLO-Output-Dir: ${run}/${experiment}`,
    ].join("\n"),
  ].join("\n");
}

const TWO_SLOTS: Slot[] = [
  { replica: 0, node: "9", index: 0 },
  { replica: 1, node: "9", index: 0 },
];
const ONE_SLOT: Slot[] = [{ replica: 0, node: "9", index: 0 }];

/** Appends a successful experiment with its own pictures and its own `steps` to the run's branch and the output directory. */
function appendExperiment(target: string, run: string, experiment: string, steps: number, after: number, slots: Slot[]): string {
  const commit = commitOnBranch(target, run, experimentMessage(run, experiment, after), steps);
  writeArtifacts(target, join(run, experiment), experiment, `${run}/${experiment}`, slots);
  return commit;
}

type Built = { path: string; baseline: string; older1: string; older2: string; newer1: string; newer2: string };

/** An Optimus-style target made with plain Git; see the header for its two runs. */
function buildTarget(path: string): Built {
  mkdirSync(path, { recursive: true });
  git(path, "init", "-b", "main");
  write(join(path, ".gitignore"), "clo/output/\n");
  write(join(path, "clo", "manifest.json"), '{"id": "lighthouse", "platform": "comfy-opt"}\n');
  write(join(path, "clo", "policy.yaml"), `objective:\n  primary_metric: ${METRIC}\n  direction: maximize\n`);
  write(join(path, "surfaces", "sampler.yaml"), surface(START_STEPS));
  write(join(path, "template.json"), `${template}\n`);
  git(path, "add", ".gitignore", "clo/manifest.json", "clo/policy.yaml", "surfaces/sampler.yaml", "template.json");
  git(path, "commit", "-m", "Prepare the target");

  const metrics = JSON.stringify({ metrics_before: {}, metrics_after: { [METRIC]: 0.4 } }, null, 2);
  const baselineMessage = [
    `clo: baseline ${OLDER}`,
    "",
    [`CLO-Run: ${OLDER}`, "CLO-Baseline: measured", `CLO-Primary-Metric: ${METRIC}`, "CLO-Primary-After: 0.4", "CLO-Schema: 1"].join("\n"),
    "",
    `\`\`\`clo-metrics\n${metrics}\n\`\`\``,
  ].join("\n");
  const baseline = commitOnBranch(path, OLDER, baselineMessage);
  writeArtifacts(path, join(OLDER, "baseline"), "baseline", `${OLDER}/baseline`, ONE_SLOT);
  const older1 = appendExperiment(path, OLDER, "exp-001", 21, 0.6, TWO_SLOTS);
  const older2 = appendExperiment(path, OLDER, "exp-002", 26, 0.7, ONE_SLOT);

  commitOnBranch(path, NEWER, `clo: start run ${NEWER}`);
  const newer1 = appendExperiment(path, NEWER, "exp-001", 22, 0.5, ONE_SLOT);
  const newer2 = appendExperiment(path, NEWER, "exp-002", 27, 0.55, ONE_SLOT);
  return { path, baseline, older1, older2, newer1, newer2 };
}

async function openThroughChooser(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
}

/** Opens one run's experiment through the sidebar and the run's list, as a reader would. */
async function selectExperiment(page: Page, run: string, experiment: string, commit: string): Promise<void> {
  const runs = page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" });
  await runs.getByRole("link", { name: `${BRANCH_PREFIX}${run}`, exact: true }).click();
  await page.getByRole("main").getByRole("list", { name: "Experiments" }).getByRole("link", { name: new RegExp(experiment) }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/[^/]+/experiments/${commit}$`));
}

async function imageBytes(page: Page, source: string): Promise<Buffer> {
  const response = await page.request.get(new URL(source, page.url()).toString());
  expect(response.ok()).toBe(true);
  return Buffer.from(await response.body());
}

async function expectPicture(page: Page, picture: Locator, expected: Buffer): Promise<void> {
  await expect(picture).toBeVisible();
  await expect.poll(() => picture.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
  expect((await imageBytes(page, (await picture.getAttribute("src"))!)).equals(expected)).toBe(true);
}

/** The edit summary's rows as cell text, without the heading row. */
async function editRows(summary: Locator): Promise<string[][]> {
  const rows = summary.getByRole("row");
  const count = await rows.count();
  const texts: string[][] = [];
  for (let position = 1; position < count; position++) texts.push(await rows.nth(position).getByRole("cell").allTextContents());
  return texts;
}

test("an earlier experiment keeps its base, images and edits when its run advances and the page reloads with a cold cache", async ({ page, studio }) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, OLDER, "exp-001", target.older1);
  const selectedUrl = page.url();
  const main = page.getByRole("main");

  async function expectEarlierComparison(): Promise<void> {
    // The selection and the subject a message would carry: the run's branch and the full commit chosen.
    await expect(main.getByText(target.older1, { exact: true })).toBeVisible();
    const subject = main.getByRole("region", { name: "Message subject", exact: true });
    await expect(subject).toContainText(`${BRANCH_PREFIX}${OLDER}`);
    await expect(subject).toContainText(target.older1);

    // Both sides' images: the selected record's two slots, in the Outputs list, and the run baseline's single picture.
    const selected = main.getByRole("region", { name: "Selected images", exact: true });
    const outputs = selected.getByRole("list", { name: "Outputs" });
    await expect(outputs.getByRole("listitem")).toHaveCount(TWO_SLOTS.length);
    for (const [position, slot] of TWO_SLOTS.entries()) {
      const item = outputs.getByRole("listitem").nth(position);
      await expect(item).toContainText(slotLabel(slot));
      await expectPicture(page, item.getByRole("img"), slotImage(`${OLDER}/exp-001`, slot));
    }
    const base = main.getByRole("region", { name: "Base images", exact: true });
    await expect(base).toContainText("Measured parent");
    await expect(base).toContainText("Run baseline");
    await expect(base).toContainText(`Commit ${target.baseline}`);
    await expectPicture(page, base.getByRole("img", { name: "Base image of the run baseline" }), slotImage(`${OLDER}/baseline`, ONE_SLOT[0]!));

    // The edits between those two revisions only, and the same diff text behind them.
    const summary = main.getByRole("region", { name: "Edit summary", exact: true });
    expect(await editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "21"]]);
    const diff = main.getByRole("region", { name: "Source diff", exact: true });
    const toggle = diff.getByRole("button", { name: "Show the unified diff" });
    if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
    await expect(diff.getByLabel("Unified diff text")).toContainText("+  steps: 21");
    await expect(diff.getByLabel("Unified diff text")).not.toContainText("steps: 26");

    // Measures keep their names with both sides, and checks and evidence are shown as recorded.
    const measures = main.getByRole("region", { name: "Measures", exact: true });
    const measure = measures.getByRole("row", { name: new RegExp(METRIC) });
    await expect(measure.getByRole("rowheader")).toHaveText(METRIC);
    await expect(measure.getByRole("cell")).toHaveText(["0.6", "0.4"]);
    const checks = main.getByRole("region", { name: "Checks", exact: true });
    await expect(checks).toContainText("passed");
    await expect(checks).toContainText(`Evidence reference: evidence/${OLDER}/exp-001.json`);
  }

  await expectEarlierComparison();

  // The branch advances by one real commit and the page reloads, so the viewer's cache is empty.
  const advanced = appendExperiment(target.path, OLDER, "exp-003", 30, 0.8, ONE_SLOT);
  expect(git(target.path, "rev-parse", `${BRANCH_PREFIX}${OLDER}`)).toBe(advanced);
  await page.reload();

  await expect(page).toHaveURL(selectedUrl);
  await expectEarlierComparison();
  await expect(main.getByText(advanced, { exact: true })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).not.toContainText(advanced);
});

test("an explicit base changes the summary and diff and leaves the selection and message subject alone", async ({ page, studio }) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, OLDER, "exp-002", target.older2);
  const selectedUrl = page.url();
  const main = page.getByRole("main");
  const subject = main.getByRole("region", { name: "Message subject", exact: true });
  const summary = main.getByRole("region", { name: "Edit summary", exact: true });
  const diff = main.getByRole("region", { name: "Source diff", exact: true });
  const base = main.getByRole("region", { name: "Base images", exact: true });

  // The measured parent of the second experiment is the first, by derivation.
  await expect(base).toContainText("Measured parent");
  await expect(base).toContainText("exp-001");
  await expect(base).toContainText("Basis: derived");
  expect(await editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "21", "26"]]);
  await expect(base.getByRole("list", { name: "Base slots" }).getByRole("listitem")).toHaveCount(TWO_SLOTS.length);

  // The user picks the run's baseline: its own run's records are offered first.
  const picker = main.getByRole("combobox", { name: "Compare with" });
  const groups = await picker.locator("optgroup").evaluateAll((elements) => elements.map((element) => (element as HTMLOptGroupElement).label));
  expect(groups).toEqual([`${BRANCH_PREFIX}${OLDER}`, `${BRANCH_PREFIX}${NEWER}`]);
  await picker.selectOption(target.baseline);

  await expect(base).toContainText("Selected base");
  await expect(base).toContainText("Run baseline");
  await expect(base).not.toContainText("Basis:");
  await expectPicture(page, base.getByRole("img", { name: "Base image of the run baseline" }), slotImage(`${OLDER}/baseline`, ONE_SLOT[0]!));
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "26"]]);
  await diff.getByRole("button", { name: "Show the unified diff" }).click();
  await expect(diff.getByLabel("Unified diff text")).toContainText("-  steps: 20");
  await expect(diff.getByLabel("Unified diff text")).toContainText("+  steps: 26");

  // Selection and subject did not move, and the selected record keeps its own picture. The path stays the selection's and the
  // chosen base is the whole query.
  await expect(page).toHaveURL(`${selectedUrl}?base=${target.baseline}`);
  expect(new URL(page.url()).pathname).toBe(new URL(selectedUrl).pathname);
  await expect(subject).toContainText(`${BRANCH_PREFIX}${OLDER}`);
  await expect(subject).toContainText(target.older2);
  await expectPicture(page, main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-002" }), slotImage(`${OLDER}/exp-002`, ONE_SLOT[0]!));

  // The explicit base is in the address: a cold reload opens it again, and back and forward restore each choice.
  await expect(page).toHaveURL(`${selectedUrl}?base=${target.baseline}`);
  await page.reload();
  await expect(page).toHaveURL(`${selectedUrl}?base=${target.baseline}`);
  await expect(base).toContainText("Selected base");
  await expect(base).toContainText("Run baseline");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "26"]]);
  await expect(subject).toContainText(target.older2);

  await page.goBack();
  await expect(page).toHaveURL(selectedUrl);
  await expect(base).toContainText("Measured parent");
  await expect(picker).toHaveValue("");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "21", "26"]]);
  await expect(subject).toContainText(target.older2);

  await page.goForward();
  await expect(page).toHaveURL(`${selectedUrl}?base=${target.baseline}`);
  await expect(base).toContainText("Selected base");
  await expect(picker).toHaveValue(target.baseline);
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "20", "26"]]);
  await expect(subject).toContainText(target.older2);

  // A base from the other run is allowed, and its measures are not presented as on a shared scale.
  await picker.selectOption(target.newer1);
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "22", "26"]]);
  await expect(main.getByRole("region", { name: "Measures", exact: true })).toContainText("another run");
  await expect(page).toHaveURL(`${selectedUrl}?base=${target.newer1}`);
  expect(new URL(page.url()).pathname).toBe(new URL(selectedUrl).pathname);
  await expect(subject).toContainText(target.older2);

  // Back to the automatic base.
  await picker.selectOption({ label: "Measured parent (automatic)" });
  await expect(page).toHaveURL(selectedUrl);
  await expect(base).toContainText("Measured parent");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "21", "26"]]);
});

test("a record with no measured parent explains it and still shows its images and measures", async ({ page, studio }) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, NEWER, "exp-001", target.newer1);
  const main = page.getByRole("main");

  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("no measured parent");
  await expect(base.getByRole("img")).toHaveCount(0);
  // The missing base is not an empty diff: no edits are claimed and the reason is the missing base.
  const summary = main.getByRole("region", { name: "Edit summary", exact: true });
  await expect(summary).toContainText("no comparison base");
  await expect(summary).not.toContainText("No workflow edits");
  await expect(main.getByRole("region", { name: "Source diff", exact: true })).toContainText("no comparison base");

  await expectPicture(page, main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-001" }), slotImage(`${NEWER}/exp-001`, ONE_SLOT[0]!));
  const measure = main.getByRole("region", { name: "Measures", exact: true }).getByRole("row", { name: new RegExp(METRIC) });
  await expect(measure).toContainText("0.5");
  await expect(measure).toContainText("not measured");

  // The user can still choose any recorded base for it.
  await main.getByRole("combobox", { name: "Compare with" }).selectOption(target.newer2);
  await expect(base).toContainText("Selected base");
  await expect.poll(() => editRows(summary)).toEqual([["3", "KSampler", "steps", "changed", "27", "22"]]);
});

test("a base that no longer resolves is shown as absent and nothing stands in for it", async ({ page, studio }) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, OLDER, "exp-002", target.older2);
  const selectedUrl = page.url();
  const main = page.getByRole("main");

  await page.goto(`${selectedUrl}?base=${"9".repeat(40)}`);

  const base = main.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("The chosen base is not available");
  await expect(base).not.toContainText("Measured parent");
  await expect(base.getByRole("img")).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Edit summary", exact: true })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Measures", exact: true })).toHaveCount(0);
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).toContainText(target.older2);
  await expectPicture(page, main.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-002" }), slotImage(`${OLDER}/exp-002`, ONE_SLOT[0]!));

  // Choosing a recorded base from the same page replaces the absence with that base.
  await main.getByRole("combobox", { name: "Compare with" }).selectOption(target.baseline);
  await expect(base).toContainText("Selected base");
  await expect(base).not.toContainText("The chosen base is not available");
});

test("at 1440 by 1200 the images, summary and diff share the main region and the comparison is saved as a screenshot", async ({ page, studio }, testInfo) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, OLDER, "exp-002", target.older2);
  const main = page.getByRole("main");
  const comparison = main.getByRole("region", { name: "Comparison", exact: true });
  await expect(comparison.getByRole("img", { name: "Output of exp-002" })).toBeVisible();
  await expectPicture(page, comparison.getByRole("list", { name: "Base slots" }).getByRole("img").first(), slotImage(`${OLDER}/exp-001`, TWO_SLOTS[0]!));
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
  const pictures = [comparison.getByRole("img", { name: "Output of exp-002" }), comparison.getByRole("list", { name: "Base slots" }).getByRole("img").first()];
  for (const [position, picture] of pictures.entries()) {
    const box = (await picture.boundingBox())!;
    expect(box.width, `picture ${position} width`).toBeLessThanOrEqual(257);
    expect(box.height, `picture ${position} height`).toBeLessThanOrEqual(260);
  }
  const slots = comparison.getByRole("list", { name: "Base slots" }).getByRole("listitem");
  await expect(slots).toHaveCount(TWO_SLOTS.length);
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
  await expect(comparison.getByLabel("Unified diff text")).toContainText("+  steps: 26");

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
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  // An abandoned record made on the run's tip without touching its tree, carrying its own evidence, one retained picture and an
  // explicit measured-parent trailer that names the run's latest experiment, whose tree it shares.
  const message = [
    "clo-abandoned: exp-003 (no_viable_change)",
    "",
    '```json\n{"reason": "no_viable_change"}\n```',
    "",
    [
      `CLO-Run: ${OLDER}`,
      "CLO-Experiment: exp-003",
      "CLO-Outcome: abandoned",
      "CLO-Abandoned: no_viable_change",
      `CLO-Measured-Parent: ${target.older2}`,
      `CLO-Evidence: evidence/${OLDER}/exp-003.json`,
      "CLO-Schema: 1",
      `CLO-Output-Dir: ${OLDER}/exp-003`,
    ].join("\n"),
  ].join("\n");
  const abandoned = commitOnBranch(target.path, OLDER, message);
  writeArtifacts(target.path, join(OLDER, "exp-003"), "exp-003", `${OLDER}/exp-003`, ONE_SLOT);

  await openThroughChooser(page, studio.url, target.path);
  await selectExperiment(page, OLDER, "exp-003", abandoned);
  const main = page.getByRole("main");

  // What the record itself states stays: the abandonment, its reason and the subject a message would carry.
  await expect(main.getByText("Abandoned", { exact: true })).toBeVisible();
  await expect(main.getByText("Reason: no_viable_change")).toBeVisible();
  await expect(main.getByRole("region", { name: "Message subject", exact: true })).toContainText(abandoned);

  // Its retained image is inspectable, and the same comparison controls and base sit beside it.
  const comparison = main.getByRole("region", { name: "Comparison", exact: true });
  await expect(comparison.getByRole("combobox", { name: "Compare with" })).toBeVisible();
  await expectPicture(page, comparison.getByRole("region", { name: "Selected images", exact: true }).getByRole("img", { name: "Output of exp-003" }), slotImage(`${OLDER}/exp-003`, ONE_SLOT[0]!));
  const base = comparison.getByRole("region", { name: "Base images", exact: true });
  await expect(base).toContainText("Measured parent");
  await expect(base).toContainText("recorded by the record itself");
  await expect(base).toContainText(`Commit ${target.older2}`);

  // The tree is the tip's own, so the known diff is empty and no edits are listed.
  await expect(comparison.getByRole("region", { name: "Edit summary", exact: true })).toContainText("No workflow edits");
  const diff = comparison.getByRole("region", { name: "Source diff", exact: true });
  await expect(diff).toContainText("The diff is empty");
  await expect(diff.getByRole("button", { name: "Show the unified diff" })).toHaveCount(0);
});
