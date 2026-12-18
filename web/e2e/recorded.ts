import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { type Locator, type Page } from "@playwright/test";
import { expect, type RecordedSlot } from "./studio";

/*
 * What the recorded-project specs share. The projects they read are built by `tests/recorded_support.py` (see `studio.recorded`);
 * nothing here writes a project, and no spec builds a commit message or a picture of its own.
 */

/** The label a slot of an experiment's outputs carries. */
export const slotLabel = (slot: Pick<RecordedSlot, "replica" | "node" | "index">) => `Replica ${slot.replica} · node ${slot.node} · output ${slot.index}`;

const sha256 = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");

export function git(directory: string, ...args: string[]): string {
  return execFileSync("git", ["-c", "user.name=CLO", "-c", "user.email=clo@local", ...args], { cwd: directory, encoding: "utf8" }).trim();
}

/** Every file of the project, `.git` included, with its size and content hash, and its refs and status, so any write shows. */
export function snapshot(target: string): string {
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

export async function openThroughChooser(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sidebar" })).toBeVisible();
}

/** Opens one run's experiment through the sidebar and the run's list, as a reader would. */
export async function selectExperiment(page: Page, branch: string, experiment: string, commit: string): Promise<void> {
  const runs = page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" });
  await runs.getByRole("link", { name: branch, exact: true }).click();
  await page.getByRole("main").getByRole("list", { name: "Experiments" }).getByRole("link", { name: new RegExp(experiment) }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/[^/]+/experiments/${commit}$`));
}

export async function imageBytes(page: Page, source: string): Promise<Buffer> {
  const response = await page.request.get(new URL(source, page.url()).toString());
  expect(response.ok()).toBe(true);
  return Buffer.from(await response.body());
}

/** The picture is shown, decoded, and is exactly the bytes expected. */
export async function expectPicture(page: Page, picture: Locator, expected: Buffer): Promise<void> {
  await expect(picture).toBeVisible();
  await expect.poll(() => picture.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
  expect((await imageBytes(page, (await picture.getAttribute("src"))!)).equals(expected)).toBe(true);
}

/** The edit summary's rows as cell text, without the heading row. */
export async function editRows(summary: Locator): Promise<string[][]> {
  const rows = summary.getByRole("row");
  const count = await rows.count();
  const texts: string[][] = [];
  for (let position = 1; position < count; position++) texts.push(await rows.nth(position).getByRole("cell").allTextContents());
  return texts;
}

/** Expands the source diff when it is collapsed. A new comparison remounts the diff, so the text is not assumed to stay open. */
export async function openDiff(diff: Locator): Promise<void> {
  const toggle = diff.getByRole("button", { name: "Show the unified diff" });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
}
