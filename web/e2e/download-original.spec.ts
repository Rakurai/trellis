import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { type Page } from "@playwright/test";
import { expect, PIXEL_PNG, seedUnverifiedResult, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * Slice #283, R3 and R4: the operator saves one original retained image with the browser's own download. The project and
 * its finished attempt are plain Git and PNG files written before the studio opens the project, as accept-main.spec.ts
 * does; no engine, model or render runs. The retained image is a valid synthetic PNG whose tEXt chunks carry a prompt and a
 * workflow, and its output kept no score. The attempt's record keeps no output digest, as one written before digests
 * were kept. The first test saves it with a click and proves the saved bytes are the retained ones, the neighbor offers
 * nothing and the studio wrote nothing. The second saves it from the keyboard. The third replaces the retained file after
 * the link was shown and proves the stale link is refused while a fresh view offers the replacement.
 */

const PROMPT = '{"3":{"class_type":"KSampler"}} SYNTHETIC-PROMPT-5d2b';
const WORKFLOW = '{"nodes":[{"id":3,"type":"KSampler"}],"note":"SYNTHETIC-WORKFLOW-9c41"}';

function crc32(bytes: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function textChunk(keyword: string, text: string): Buffer {
  const body = Buffer.concat([Buffer.from("tEXt"), Buffer.from(`${keyword}\0${text}`)]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(body.length - 4);
  const checksum = Buffer.alloc(4);
  checksum.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, checksum]);
}

/** The synthetic PNG with a prompt and a workflow tEXt chunk inserted before its end chunk. */
function withMetadata(png: Buffer, prompt: string, workflow: string): Buffer {
  const end = png.length - 12;
  return Buffer.concat([png.subarray(0, end), textChunk("prompt", prompt), textChunk("workflow", workflow), png.subarray(end)]);
}

function treeState(root: string): Record<string, string> {
  const state: Record<string, string> = {};
  const walk = (directory: string): void => {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      const path = join(directory, entry.name);
      if (entry.isDirectory()) walk(path);
      else state[path.slice(root.length)] = `${statSync(path).mtimeMs}:${createHash("sha256").update(readFileSync(path)).digest("hex")}`;
    }
  };
  walk(root);
  return state;
}

function git(project: string, ...args: string[]): string {
  return execFileSync("git", args, { cwd: project, encoding: "utf8" }).trim();
}

async function openResult(page: Page, url: string, project: string, attemptId: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(project);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
  await page.goto(`${url}/results/${attemptId}`);
}

test("the Download link saves the retained image's exact bytes, prompt and workflow included, and the studio writes nothing", async ({
  page,
  studio,
}, testInfo) => {
  const original = withMetadata(PIXEL_PNG, PROMPT, WORKFLOW);
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), { retainImage: true, imageBytes: original, neighbor: true });
  await openResult(page, studio.url, seeded.project, seeded.attemptId);

  const result = page.getByRole("region", { name: "Result" });
  const figure = result.getByRole("figure", { name: "Output 1" });
  await expect(figure.getByRole("img", { name: "Output 1" })).toBeVisible();
  const link = figure.getByRole("link", { name: /^Download Output 1/ });
  await expect(link).toBeVisible();
  await expect(result.getByRole("figure", { name: "Output 2" }).getByRole("link", { name: /Download/ })).toHaveCount(0);
  await expect(result.getByText("Image unavailable")).toBeVisible();
  await expect(result.getByRole("link", { name: /^Download/ })).toHaveCount(1);
  // Viewing records its location once; wait for that write so the snapshot is of the settled project.
  await expect.poll(() => Object.keys(treeState(seeded.project)).some((path) => path.endsWith("location.json"))).toBe(true);
  const before = treeState(seeded.project);
  const refs = git(seeded.project, "for-each-ref");

  const [download] = await Promise.all([page.waitForEvent("download"), link.click()]);
  const saved = testInfo.outputPath("saved.png");
  await download.saveAs(saved);

  expect(await download.failure()).toBeNull();
  expect(download.suggestedFilename()).toMatch(/^[A-Za-z0-9._-]+\.png$/);
  expect(download.suggestedFilename()).not.toContain(seeded.project);
  expect(download.suggestedFilename()).not.toContain("SYNTHETIC");
  expect(readFileSync(saved).equals(original)).toBe(true);
  expect(readFileSync(saved).includes(Buffer.from(PROMPT))).toBe(true);
  expect(readFileSync(saved).includes(Buffer.from(WORKFLOW))).toBe(true);
  expect(page.url()).toBe(`${studio.url}/results/${seeded.attemptId}`);
  await expect(figure.getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(treeState(seeded.project)).toEqual(before);
  expect(git(seeded.project, "for-each-ref")).toBe(refs);
  expect(git(seeded.project, "status", "--porcelain")).toBe("");

  const neighbor = await page.request.get(`${studio.url}/api/project/attempts/${seeded.attemptId}/outputs/output-2/download`);
  expect(neighbor.status()).toBe(404);
});

test("the Download link is reached with the keyboard and Enter saves the same bytes", async ({ page, studio }, testInfo) => {
  const original = withMetadata(PIXEL_PNG, PROMPT, WORKFLOW);
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), { retainImage: true, imageBytes: original });
  await openResult(page, studio.url, seeded.project, seeded.attemptId);

  const link = page.getByRole("region", { name: "Result" }).getByRole("link", { name: /^Download Output 1/ });
  await expect(link).toBeVisible();
  await link.focus();
  await expect(link).toBeFocused();

  const [download] = await Promise.all([page.waitForEvent("download"), page.keyboard.press("Enter")]);
  const saved = testInfo.outputPath("keyboard.png");
  await download.saveAs(saved);

  expect(await download.failure()).toBeNull();
  expect(readFileSync(saved).equals(original)).toBe(true);
  expect(page.url()).toBe(`${studio.url}/results/${seeded.attemptId}`);
});

test("a link shown before the retained file was replaced is refused and a fresh view saves the replacement", async ({
  page,
  studio,
}, testInfo) => {
  const original = withMetadata(PIXEL_PNG, PROMPT, WORKFLOW);
  const replacement = withMetadata(PIXEL_PNG, "SYNTHETIC-PROMPT-REPLACED", WORKFLOW);
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), { retainImage: true, imageBytes: original });
  await openResult(page, studio.url, seeded.project, seeded.attemptId);

  const link = page.getByRole("region", { name: "Result" }).getByRole("link", { name: /^Download Output 1/ });
  await expect(link).toBeVisible();
  const staleUrl = await link.getAttribute("href");
  expect(staleUrl).not.toBeNull();
  writeFileSync(join(seeded.project, ".git", "trellis-studio", "attempts", seeded.attemptId, "outputs", "output-1.png"), replacement);

  const stale = await page.request.get(`${studio.url}${staleUrl}`);
  expect(stale.status()).toBe(409);
  expect((await stale.body()).includes(Buffer.from(PROMPT))).toBe(false);

  await page.reload();
  const fresh = page.getByRole("region", { name: "Result" }).getByRole("link", { name: /^Download Output 1/ });
  await expect(fresh).toBeVisible();
  expect(await fresh.getAttribute("href")).not.toBe(staleUrl);
  const [download] = await Promise.all([page.waitForEvent("download"), fresh.click()]);
  const saved = testInfo.outputPath("replacement.png");
  await download.saveAs(saved);
  expect(readFileSync(saved).equals(replacement)).toBe(true);
});
