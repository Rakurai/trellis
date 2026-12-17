import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { deflateSync } from "node:zlib";
import { type Page } from "@playwright/test";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * Slice #248, S4.1, S4.3 and S4.4: an earlier experiment and its message subject stay put while the run's branch advances and
 * the page reloads with a cold viewer cache. Everything is built here with real Git and PNGs in a directory the test owns. The
 * target is read through the application only; the one write is the test's own commit on a disposable branch, made with Git
 * plumbing so the target's checkout stays as the viewer found it. The helpers repeat those of `browse-outputs.spec.ts`,
 * which stays as it was.
 */

const OLDER = "run-20261201-101500";
const NEWER = "run-20261203-094500";
const BRANCH_PREFIX = "clo/experiments/";
const METRIC = "weighted_blend";
const SIDE = 32;
const ABANDON_REASON = "no_viable_change";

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

/** Every file of the target, `.git` included, with its size and content hash, and its refs and status, so any write shows. */
function snapshot(target: string): string {
  const files: string[] = [];
  const walk = (directory: string): void => {
    for (const name of readdirSync(directory).sort()) {
      const path = join(directory, name);
      if (statSync(path).isDirectory()) walk(path);
      else files.push(`${path.slice(target.length)} ${statSync(path).size} ${sha256(readFileSync(path))}`);
    }
  };
  walk(target);
  return [git(target, "for-each-ref"), git(target, "rev-parse", "HEAD"), git(target, "--no-optional-locks", "status", "--porcelain", "--ignored"), ...files].join("\n");
}

/** A commit on the run's branch (or on `main` when the branch is new) made without a checkout, so `HEAD` and the files stay put. */
function commitOnBranch(target: string, run: string, message: string): string {
  const ref = `refs/heads/${BRANCH_PREFIX}${run}`;
  let base: string;
  try {
    base = git(target, "rev-parse", "--verify", "--quiet", `${ref}^{commit}`);
  } catch {
    base = git(target, "rev-parse", "main");
  }
  const commit = git(target, "commit-tree", `${base}^{tree}`, "-p", base, "-m", message);
  git(target, "update-ref", ref, commit);
  return commit;
}

function experimentMessage(run: string, experiment: string, outcome: "success" | "abandoned"): string {
  const tail = [`CLO-Run: ${run}`, `CLO-Experiment: ${experiment}`, `CLO-Outcome: ${outcome}`];
  if (outcome === "abandoned") {
    return [`clo-abandoned: ${experiment} (${ABANDON_REASON})`, "", `\`\`\`json\n{"reason": "${ABANDON_REASON}"}\n\`\`\``, "", [...tail, `CLO-Abandoned: ${ABANDON_REASON}`, "CLO-Schema: 1"].join("\n")].join("\n");
  }
  return [
    `clo-exp: ${experiment} in ${run}`,
    "",
    "Hypothesis:\nMore steps.",
    "",
    [...tail, `CLO-Primary-Metric: ${METRIC}`, "CLO-Primary-Before: 0.0", "CLO-Primary-After: 0.5", "CLO-Schema: 1", `CLO-Output-Dir: ${run}/${experiment}`].join("\n"),
  ].join("\n");
}

const TWO_SLOTS: Slot[] = [
  { replica: 0, node: "9", index: 0 },
  { replica: 1, node: "9", index: 0 },
];
const ONE_SLOT: Slot[] = [{ replica: 0, node: "9", index: 0 }];

/** Appends a successful experiment with its own picture to the run's branch and the output directory. */
function appendExperiment(target: string, run: string, experiment: string, slots: Slot[]): string {
  const commit = commitOnBranch(target, run, experimentMessage(run, experiment, "success"));
  writeArtifacts(target, join(run, experiment), experiment, `${run}/${experiment}`, slots);
  return commit;
}

type Built = { path: string; earlier: string; abandoned: string; baseline: string };

/**
 * An Optimus-style target made with plain Git. The earlier run starts with a measured baseline whose primary measure is zero,
 * then an experiment with two retained pictures and an abandoned record with no media. The later run, which shares the earlier
 * branch's prefix and repeats `exp-001`, starts as the pinned producer does: an empty commit that measures nothing.
 */
function buildTarget(path: string, marked = false): Built {
  mkdirSync(path, { recursive: true });
  git(path, "init", "-b", "main");
  // A committed marker makes the same repository a Studio project instead of an external target.
  if (marked) {
    write(join(path, "trellis-project.json"), '{"format": 1}\n');
    git(path, "add", "trellis-project.json");
  }
  write(join(path, ".gitignore"), "clo/output/\n");
  write(join(path, "clo", "manifest.json"), '{"id": "lighthouse", "platform": "comfy-opt"}\n');
  write(join(path, "clo", "policy.yaml"), `objective:\n  primary_metric: ${METRIC}\n  direction: maximize\n`);
  write(join(path, "template.json"), '{"nodes": []}\n');
  git(path, "add", ".gitignore", "clo/manifest.json", "clo/policy.yaml", "template.json");
  git(path, "commit", "-m", "Prepare the target");

  const metrics = JSON.stringify({ metrics_before: {}, metrics_after: { [METRIC]: 0.0 } }, null, 2);
  const baselineMessage = [
    `clo: baseline ${OLDER}`,
    "",
    [`CLO-Run: ${OLDER}`, "CLO-Baseline: measured", `CLO-Primary-Metric: ${METRIC}`, "CLO-Primary-After: 0.0", "CLO-Schema: 1"].join("\n"),
    "",
    `\`\`\`clo-metrics\n${metrics}\n\`\`\``,
  ].join("\n");
  const baseline = commitOnBranch(path, OLDER, baselineMessage);
  writeArtifacts(path, join(OLDER, "baseline"), "baseline", `${OLDER}/baseline`, ONE_SLOT);
  const earlier = appendExperiment(path, OLDER, "exp-001", TWO_SLOTS);
  const abandoned = commitOnBranch(path, OLDER, experimentMessage(OLDER, "exp-002", "abandoned"));

  commitOnBranch(path, NEWER, `clo: start run ${NEWER}`);
  appendExperiment(path, NEWER, "exp-001", ONE_SLOT);
  return { path, earlier, abandoned, baseline };
}

async function openThroughChooser(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
}

/** The explanation is shown and nothing that sends, references or approves is offered. */
async function expectReadOnly(page: Page): Promise<void> {
  await expect(page.getByRole("status", { name: "Read-only project" })).toContainText("read-only");
  await expect(page.getByRole("textbox", { name: "Message" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Send" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "References" })).toHaveCount(0);
  await expect(page.getByLabel("Reference image")).toHaveCount(0);
}

async function imageBytes(page: Page, source: string): Promise<Buffer> {
  const response = await page.request.get(new URL(source, page.url()).toString());
  expect(response.ok()).toBe(true);
  return Buffer.from(await response.body());
}

test("an earlier experiment, its image and its message subject stay selected when the run advances and the page reloads", async ({ page, studio }, testInfo) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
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
  for (const run of [OLDER, NEWER]) {
    const link = runs.getByRole("link", { name: `${BRANCH_PREFIX}${run}`, exact: true });
    await expect(link).toHaveAccessibleName(`${BRANCH_PREFIX}${run}`);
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

  // The earlier run's start is a measured baseline of zero; the later run's start was not measured.
  await runs.getByRole("link", { name: `${BRANCH_PREFIX}${NEWER}`, exact: true }).click();
  const main = page.getByRole("main");
  const unmeasured = main.getByRole("region", { name: "Baseline" });
  await expect(unmeasured).toContainText("not measured");
  await expect(unmeasured.getByRole("link")).toHaveCount(0);
  await expect(unmeasured).not.toContainText(METRIC);

  await runs.getByRole("link", { name: `${BRANCH_PREFIX}${OLDER}`, exact: true }).click();
  const baseline = main.getByRole("region", { name: "Baseline" });
  await expect(baseline).toContainText("Measured baseline");
  await expect(baseline).toContainText(`${METRIC}: 0.0`);
  await baseline.getByRole("link", { name: "Open the baseline" }).click();
  await expect(page).toHaveURL(/\/runs\/[^/]+\/baseline$/);
  await expect(main.getByText(target.baseline)).toBeVisible();
  const baselineImage = main.getByRole("img", { name: "Output of the baseline" });
  await expect(baselineImage).toBeVisible();
  expect((await imageBytes(page, (await baselineImage.getAttribute("src"))!)).equals(slotImage(`${OLDER}/baseline`, ONE_SLOT[0]!))).toBe(true);

  // An abandoned record states its reason, and its missing media are explained separately.
  await main.getByRole("link", { name: "Back to the run" }).click();
  await expect(main.getByRole("list", { name: "Experiments" }).getByRole("listitem")).toHaveCount(2);
  await page.goto(new URL(`/runs/${new URL(page.url()).pathname.split("/")[2]}/experiments/${target.abandoned}`, page.url()).toString());
  await expect(main.getByText("Abandoned", { exact: true })).toBeVisible();
  await expect(main.getByText(`Reason: ${ABANDON_REASON}`)).toBeVisible();
  // Only the selected record's own region holds no image; the base beside it is identified and distinct.
  await expect(main.getByRole("region", { name: "Selected images" }).getByRole("img")).toHaveCount(0);
  const abandonedBase = main.getByRole("region", { name: "Base images" });
  await expect(abandonedBase).toContainText("Comparison base");
  await expect(abandonedBase.getByRole("img").first()).toBeVisible();
  await expect(main.getByRole("region", { name: "Message subject" })).toContainText(target.abandoned);

  // Open the earlier experiment through the run's list.
  await main.getByRole("link", { name: "Back to the run" }).click();
  await main.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /exp-001/ }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/[^/]+/experiments/${target.earlier}$`));
  const selectedUrl = page.url();
  await expect(main.getByText(target.earlier, { exact: true })).toBeVisible();
  const subject = main.getByRole("region", { name: "Message subject" });
  await expect(subject).toContainText(`${BRANCH_PREFIX}${OLDER}`);
  await expect(subject).toContainText(target.earlier);
  const outputs = main.getByRole("list", { name: "Outputs" });
  await expect(outputs.getByRole("listitem")).toHaveCount(TWO_SLOTS.length);
  const before: string[] = [];
  for (const [position, slot] of TWO_SLOTS.entries()) {
    const image = outputs.getByRole("listitem").nth(position).getByRole("img");
    await expect(image).toHaveAccessibleName(new RegExp(`^${slotLabel(slot)}`));
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
    const source = (await image.getAttribute("src"))!;
    expect((await imageBytes(page, source)).equals(slotImage(`${OLDER}/exp-001`, slot))).toBe(true);
    before.push(source);
  }

  await expectReadOnly(page);
  // Browsing through the application changed nothing in the target.
  expect(snapshot(target.path)).toBe(untouched);

  // The branch advances by one real commit and the page reloads, so the viewer's cache is empty.
  const advanced = appendExperiment(target.path, OLDER, "exp-003", ONE_SLOT);
  const advancedSnapshot = snapshot(target.path);
  expect(git(target.path, "rev-parse", `${BRANCH_PREFIX}${OLDER}`)).toBe(advanced);
  await page.reload();

  // The same experiment, commit, subject and pictures, and not the new tip.
  await expect(page).toHaveURL(selectedUrl);
  await expect(main.getByText(target.earlier, { exact: true })).toBeVisible();
  await expect(main.getByText(advanced, { exact: true })).toHaveCount(0);
  const subjectAfter = main.getByRole("region", { name: "Message subject" });
  await expect(subjectAfter).toContainText(`${BRANCH_PREFIX}${OLDER}`);
  await expect(subjectAfter).toContainText(target.earlier);
  await expect(subjectAfter).not.toContainText(advanced);
  const outputsAfter = main.getByRole("list", { name: "Outputs" });
  await expect(outputsAfter.getByRole("listitem")).toHaveCount(TWO_SLOTS.length);
  for (const [position, slot] of TWO_SLOTS.entries()) {
    const item = outputsAfter.getByRole("listitem").nth(position);
    await expect(item).toContainText(slotLabel(slot));
    const image = item.getByRole("img");
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
    const source = (await image.getAttribute("src"))!;
    expect(source).toBe(before[position]);
    expect((await imageBytes(page, source)).equals(slotImage(`${OLDER}/exp-001`, slot))).toBe(true);
  }
  await expect(sidebar.getByRole("link", { name: `${BRANCH_PREFIX}${OLDER}`, exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("selection.png") });

  // The run's list shows the new entry and still leads to the same earlier record.
  await main.getByRole("link", { name: "Back to the run" }).click();
  const experiments = main.getByRole("list", { name: "Experiments" });
  await expect(experiments.getByRole("listitem")).toHaveCount(3);
  await expect(experiments.getByRole("link", { name: /exp-003/ })).toHaveAttribute("href", new RegExp(`/experiments/${advanced}$`));
  await expect(experiments.getByRole("link", { name: /exp-001/ })).toHaveAttribute("href", new RegExp(`/experiments/${target.earlier}$`));
  await expect(main.getByRole("region", { name: "Baseline" })).toContainText(`${METRIC}: 0.0`);

  // A restart reopens the same read-only workspace, and Studio-only direct links cannot re-enable an action.
  await studio.restart();
  for (const address of [selectedUrl, new URL("/integration", selectedUrl).toString(), new URL("/forks/fork-1", selectedUrl).toString()]) {
    await page.goto(address);
    await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
    await expectReadOnly(page);
  }
  await page.goto(selectedUrl);
  await expect(main.getByRole("region", { name: "Message subject" })).toContainText(target.earlier);
  expect(snapshot(target.path)).toBe(advancedSnapshot);
  // Nothing but opening the project was written, no event stream or Studio-only read was started, and the studio refused nothing.
  expect(sent.filter((line) => !line.startsWith("GET ") && line !== "POST /api/projects/open")).toEqual([]);
  expect(sent.filter((line) => line.includes("/api/project/events"))).toEqual([]);
  expect(refused).toEqual([]);
});

test("a marked project holding the same runs keeps its message box and attaches a reference", async ({ page, studio }) => {
  const target = buildTarget(join(studio.scratch, "marked"), true);
  await openThroughChooser(page, studio.url, target.path);

  await expect(page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" }).getByRole("link")).toHaveCount(2);
  await expect(page.getByRole("status", { name: "Read-only project" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Message" })).toBeVisible();
  const references = page.getByRole("region", { name: "References" });
  await references.getByLabel("Reference image").setInputFiles({ name: "control.png", mimeType: "image/png", buffer: png("control") });
  await references.getByRole("textbox", { name: "Purpose" }).fill("control outline");
  await references.getByLabel("Role").selectOption("palette");
  await references.getByRole("button", { name: "Attach reference" }).click();
  await expect(references.getByRole("listitem").getByText("control outline", { exact: true })).toBeVisible();
});
