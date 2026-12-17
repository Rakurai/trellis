import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { lstatSync, mkdirSync, readFileSync, readdirSync, readlinkSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { deflateSync } from "node:zlib";
import { type Page } from "@playwright/test";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

const OLDER = "run-20261201-101500";
const NEWER = "run-20261203-094500";
const SIDE = 32;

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

/** A genuine RGB PNG whose pixels differ for every seed: a solid colour from the seed crossed by a diagonal stripe. */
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

type Slot = { replica: number; node: string; index: number; kind: "good" | "missing-file" | "wrong-digest" };

/** Two replicas that repeat node 9 and output indices 0 and 1; one file is never written and one digest is wrong. */
const SLOTS: Slot[] = [
  { replica: 0, node: "9", index: 0, kind: "good" },
  { replica: 0, node: "9", index: 1, kind: "missing-file" },
  { replica: 0, node: "12", index: 0, kind: "good" },
  { replica: 1, node: "9", index: 0, kind: "good" },
  { replica: 1, node: "9", index: 1, kind: "wrong-digest" },
  { replica: 1, node: "12", index: 0, kind: "good" },
];

const slotLabel = (slot: Slot) => `Replica ${slot.replica} · node ${slot.node} · output ${slot.index}`;
const slotFile = (slot: Slot) => `outputs/replica-${slot.replica}/${slot.node}-${slot.index}/ComfyUI_00001_.png`;
const slotImage = (run: string, experiment: string, slot: Slot) => png(`${run}/${experiment}/${slot.replica}/${slot.node}/${slot.index}`);

function git(directory: string, ...args: string[]): string {
  return execFileSync("git", ["-c", "user.name=CLO", "-c", "user.email=clo@local", ...args], { cwd: directory, encoding: "utf8" }).trim();
}

function write(path: string, content: string | Buffer): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content);
}

function manifestFor(run: string, experiment: string, slots: Slot[]): object {
  const replicas = [...new Set(slots.map((slot) => slot.replica))].map((replica) => ({
    replica_index: replica,
    seeds: { "3": replica },
    outputs: slots
      .filter((slot) => slot.replica === replica)
      .map((slot) => {
        const stated = slot.kind === "wrong-digest" ? png(`${run}/${experiment}/some-other-image`) : slotImage(run, experiment, slot);
        return {
          identity: { run_id: experiment, replica_index: slot.replica, node_id: slot.node, output_index: slot.index },
          status: "scored",
          file: slotFile(slot),
          sha256: sha256(stated),
          decoded: true,
          width: SIDE,
          height: SIDE,
          scores: { weighted_blend: 0.5 },
          checks: [],
        };
      }),
  }));
  return {
    layout_version: 1,
    run_id: experiment,
    state: "complete",
    graph_sha256: "0".repeat(64),
    evaluator: { version: "test-1", kind: "stub" },
    replicas,
    aggregates: { weighted_blend: 0.5 },
    references: [],
    failure: null,
    prose: { note: "disposable" },
  };
}

function commitMessage(run: string, experiment: string, outcome: string): string {
  return [
    `clo-exp: ${experiment} in ${run}`,
    "",
    "Hypothesis:\nMore steps.",
    "",
    [
      `CLO-Run: ${run}`,
      `CLO-Experiment: ${experiment}`,
      `CLO-Outcome: ${outcome}`,
      "CLO-Primary-Metric: weighted_blend",
      "CLO-Primary-Before: 0.4",
      "CLO-Primary-After: 0.5",
      "CLO-Schema: 1",
      `CLO-Output-Dir: ${run}/${experiment}`,
    ].join("\n"),
  ].join("\n");
}

type Built = { path: string; earlierCommit: string; laterCommit: string };

/** An Optimus-style target made with plain Git: `main`, an earlier run of two experiments with several slots, and a later single-output run. */
function buildTarget(path: string): Built {
  mkdirSync(path, { recursive: true });
  git(path, "init", "-b", "main");
  write(join(path, ".gitignore"), "clo/output/\n");
  write(join(path, "clo", "manifest.json"), '{"id": "lighthouse", "platform": "comfy-opt"}\n');
  write(join(path, "clo", "policy.yaml"), "objective:\n  primary_metric: weighted_blend\n  direction: maximize\n");
  write(join(path, "template.json"), '{"nodes": []}\n');
  git(path, "add", ".gitignore", "clo/manifest.json", "clo/policy.yaml", "template.json");
  git(path, "commit", "-m", "Prepare the target");

  const commits: Record<string, string> = {};
  const runs: { run: string; experiments: { id: string; outcome: string; slots: Slot[] }[] }[] = [
    {
      run: OLDER,
      experiments: [
        { id: "exp-001", outcome: "success", slots: SLOTS },
        { id: "exp-002", outcome: "revise", slots: [{ replica: 0, node: "9", index: 0, kind: "good" }] },
      ],
    },
    { run: NEWER, experiments: [{ id: "exp-001", outcome: "success", slots: [{ replica: 0, node: "9", index: 0, kind: "good" }] }] },
  ];
  for (const { run, experiments } of runs) {
    git(path, "checkout", "-b", `clo/experiments/${run}`, "main");
    git(path, "commit", "--allow-empty", "-m", `clo: start run ${run}`);
    for (const experiment of experiments) {
      write(join(path, "template.json"), `${JSON.stringify({ nodes: [], run, after: experiment.id })}\n`);
      git(path, "add", "template.json");
      git(path, "commit", "-m", commitMessage(run, experiment.id, experiment.outcome));
      commits[`${run}/${experiment.id}`] = git(path, "rev-parse", "HEAD");
      const directory = join(path, "clo", "output", run, experiment.id);
      for (const slot of experiment.slots) {
        if (slot.kind !== "missing-file") write(join(directory, slotFile(slot)), slotImage(run, experiment.id, slot));
      }
      write(
        join(directory, "status.json"),
        JSON.stringify({ layout_version: 1, run_id: experiment.id, state: "complete", started_at: "2026-12-01T10:15:00+00:00", updated_at: "2026-12-01T10:16:00+00:00", failure: null }),
      );
      write(join(directory, "logs.txt"), "");
      write(join(directory, "manifest.json"), JSON.stringify(manifestFor(run, experiment.id, experiment.slots), null, 2));
    }
  }
  git(path, "checkout", "main");
  return { path, earlierCommit: commits[`${OLDER}/exp-001`]!, laterCommit: commits[`${NEWER}/exp-001`]! };
}

type Entry = { content: string; mtimeMs: number; mode: number };

/** Every file, link and directory under the target, `.git` included, as bytes, modification time and mode. */
function snapshot(root: string): Map<string, Entry> {
  const entries = new Map<string, Entry>();
  const visit = (directory: string): void => {
    for (const name of readdirSync(directory).sort()) {
      const path = join(directory, name);
      const info = lstatSync(path);
      const key = path.slice(root.length);
      if (info.isSymbolicLink()) entries.set(key, { content: `link:${readlinkSync(path)}`, mtimeMs: 0, mode: info.mode });
      else if (info.isDirectory()) {
        entries.set(key, { content: "directory", mtimeMs: 0, mode: info.mode });
        visit(path);
      } else entries.set(key, { content: readFileSync(path).toString("base64"), mtimeMs: info.mtimeMs, mode: info.mode });
    }
  };
  visit(root);
  return entries;
}

async function openThroughChooser(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
}

async function imageBytes(page: Page, source: string): Promise<Buffer> {
  const response = await page.request.get(new URL(source, page.url()).toString());
  expect(response.ok()).toBe(true);
  return Buffer.from(await response.body());
}

test("an earlier experiment shows each retained image of its own, explains the absent ones and leaves the source untouched", async ({
  page,
  studio,
}, testInfo) => {
  const target = buildTarget(join(studio.scratch, "lighthouse"));
  const before = snapshot(target.path);

  await openThroughChooser(page, studio.url, target.path);

  const runs = page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" });
  await expect(runs.getByRole("link")).toHaveCount(2);

  // The later run's single image, read first so nothing of the earlier experiment can borrow it.
  await runs.getByRole("link", { name: `clo/experiments/${NEWER}` }).click();
  await page.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /exp-001/ }).click();
  const later = page.getByRole("main").getByRole("img", { name: "Output of exp-001" });
  await expect(later).toBeVisible();
  const laterSource = (await later.getAttribute("src"))!;
  const laterBytes = await imageBytes(page, laterSource);
  expect(laterBytes.equals(slotImage(NEWER, "exp-001", { replica: 0, node: "9", index: 0, kind: "good" }))).toBe(true);

  // The earlier, non-latest run and its first experiment.
  await runs.getByRole("link", { name: `clo/experiments/${OLDER}` }).click();
  await page.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /exp-001/ }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/[^/]+/experiments/${target.earlierCommit}$`));
  const main = page.getByRole("main");
  await expect(main.getByText(target.earlierCommit)).toBeVisible();
  const outputs = main.getByRole("list", { name: "Outputs" });
  await expect(outputs.getByRole("listitem")).toHaveCount(SLOTS.length);

  const sources: string[] = [];
  for (const [position, slot] of SLOTS.entries()) {
    const item = outputs.getByRole("listitem").nth(position);
    await expect(item).toContainText(slotLabel(slot));
    const image = item.getByRole("img");
    if (slot.kind === "good") {
      await expect(image).toHaveCount(1);
      await expect(image).toHaveAccessibleName(new RegExp(`^${slotLabel(slot)}`));
      await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
      const source = (await image.getAttribute("src"))!;
      expect(await imageBytes(page, source)).toEqual(slotImage(OLDER, "exp-001", slot));
      sources.push(source);
    } else {
      await expect(image).toHaveCount(0);
      const words = ((await item.textContent()) ?? "").replace(slotLabel(slot), "").replace("scored", "").trim();
      expect(words.length).toBeGreaterThan(0);
    }
  }
  expect(new Set(sources).size).toBe(sources.length);
  expect(sources).not.toContain(laterSource);
  expect(sources).toHaveLength(SLOTS.filter((slot) => slot.kind === "good").length);

  // The later run's image is nowhere on the earlier experiment.
  for (const source of sources) expect((await imageBytes(page, source)).equals(laterBytes)).toBe(false);

  await page.screenshot({ path: testInfo.outputPath("experiment.png") });

  await page.reload();
  await expect(page.getByRole("main").getByRole("list", { name: "Outputs" }).getByRole("listitem")).toHaveCount(SLOTS.length);

  expect(snapshot(target.path)).toEqual(before);
});
