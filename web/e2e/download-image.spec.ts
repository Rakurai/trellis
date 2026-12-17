import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { type Page } from "@playwright/test";
import { expect, PIXEL_PNG, seedUnverifiedResult, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * Slice #266, R1 to R3: the operator saves one retained image with the browser's own download. The project and its finished
 * attempt are plain Git and PNG files written before the studio opens the project, as accept-main.spec.ts does, with a
 * synthetic PNG; no engine, model or render runs. The attempt's record keeps no output digest, as one written before digests
 * were kept, so the studio judges the file by its own bytes. The first test saves a clean image and proves the saved bytes are
 * the retained ones and that the studio wrote nothing. The second retains an image that carries text, which is shown and never
 * offered for download.
 */

const SECRET = "ENGINE-PNG-TEXT-5d2b /home/secret/private-model.safetensors";

function crc32(bytes: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return (crc ^ 0xffffffff) >>> 0;
}

/** The synthetic clean PNG with one tEXt chunk inserted before its end chunk. */
function withText(png: Buffer, text: string): Buffer {
  const body = Buffer.concat([Buffer.from("tEXt"), Buffer.from(`prompt\0${text}`)]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(body.length - 4);
  const checksum = Buffer.alloc(4);
  checksum.writeUInt32BE(crc32(body));
  const end = png.length - 12;
  return Buffer.concat([png.subarray(0, end), length, body, checksum, png.subarray(end)]);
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

async function openProject(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
}

test("the Download link saves the retained image's exact bytes under a safe name and the studio writes nothing", async ({
  page,
  studio,
}, testInfo) => {
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), { retainImage: true });
  await openProject(page, studio.url, seeded.project);
  await page.goto(`${studio.url}/results/${seeded.attemptId}`);

  const result = page.getByRole("region", { name: "Result" });
  await expect(result.getByRole("img", { name: "Output 1" })).toBeVisible();
  const link = result.getByRole("figure", { name: "Output 1" }).getByRole("link", { name: /^Download Output 1/ });
  await expect(link).toBeVisible();
  // Viewing records its location once; wait for that write so the snapshot is of the settled project.
  await expect.poll(() => existsSync(join(seeded.project, ".git", "trellis-studio", "location.json"))).toBe(true);
  const before = treeState(seeded.project);
  const refs = git(seeded.project, "for-each-ref");

  const [download] = await Promise.all([page.waitForEvent("download"), link.click()]);
  const saved = testInfo.outputPath("saved.png");
  await download.saveAs(saved);

  expect(await download.failure()).toBeNull();
  expect(download.suggestedFilename()).toMatch(/^[A-Za-z0-9._-]+\.png$/);
  expect(download.suggestedFilename()).not.toContain(seeded.project);
  expect(readFileSync(saved).equals(PIXEL_PNG)).toBe(true);
  expect(page.url()).toBe(`${studio.url}/results/${seeded.attemptId}`);
  await expect(result.getByRole("img", { name: "Output 1" })).toBeVisible();
  expect(treeState(seeded.project)).toEqual(before);
  expect(git(seeded.project, "for-each-ref")).toBe(refs);
  expect(git(seeded.project, "status", "--porcelain")).toBe("");
});

test("an image that carries text is shown, offers no download and is refused when requested directly", async ({ page, studio }) => {
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), {
    retainImage: true,
    imageBytes: withText(PIXEL_PNG, SECRET),
  });
  await openProject(page, studio.url, seeded.project);
  await page.goto(`${studio.url}/results/${seeded.attemptId}`);

  const result = page.getByRole("region", { name: "Result" });
  const figure = result.getByRole("figure", { name: "Output 1" });
  await expect(figure.getByRole("img", { name: "Output 1" })).toBeVisible();
  await expect(figure.getByText(/download unavailable/i)).toBeVisible();
  await expect(result.getByRole("link", { name: /^Download/ })).toHaveCount(0);

  const direct = await page.request.get(`${studio.url}/api/project/attempts/${seeded.attemptId}/outputs/output-1/download`);
  expect(direct.status()).toBe(422);
  const spoken = `${await direct.text()}${JSON.stringify(direct.headers())}`;
  expect(spoken).not.toContain("ENGINE-PNG-TEXT");
  expect(spoken).not.toContain("/home/secret");
  expect(spoken).not.toContain(seeded.project);
});
