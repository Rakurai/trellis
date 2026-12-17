import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { type Page } from "@playwright/test";
import { expect, seedUnverifiedResult, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * Slice #256, S6.1 to S6.4 (task #258): the operator may accept a finished result whose required check is unverified. The
 * studio shows the warning beside the check and the output, offers the action, and Main keeps the revision with its retained
 * image after the studio restarts. The project, its approved proposal version and its finished attempt are plain Git and PNG
 * files written before the studio opens the project; no engine, model or render runs, and nothing is accepted by the test
 * except through the button the operator uses.
 */

const WARNING = "Aesthetic floor could not be verified for Output 1.";
const UNAVAILABLE = "The retained image of Output 1 is no longer available.";
const CHECK = "Aesthetic floor, required, Output 1: Unverified";
const ACCEPT = "Accept baseline as Main";

async function openProject(page: Page, url: string, directory: string): Promise<void> {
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

function mainSubject(project: string): string {
  return execFileSync("git", ["log", "-1", "--format=%s", "main"], { cwd: project, encoding: "utf8" }).trim();
}

test("an unverified required check is a warning beside an enabled Accept, and the accepted revision keeps its image after a restart", async ({
  page,
  studio,
}, testInfo) => {
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), { retainImage: true });
  const { image } = seeded;
  expect(image).not.toBeNull();
  await openProject(page, studio.url, seeded.project);
  await page.goto(`${studio.url}/results/${seeded.attemptId}`);

  const result = page.getByRole("region", { name: "Result" });
  await expect(result.getByRole("img", { name: "Output 1" })).toBeVisible();
  const acceptance = page.getByRole("region", { name: "Acceptance" });
  await expect(acceptance.getByRole("listitem").filter({ hasText: CHECK })).toBeVisible();
  const warnings = acceptance.getByRole("region", { name: "Warnings" });
  await expect(warnings.getByText(WARNING)).toBeVisible();
  await expect(warnings).not.toContainText("no longer available");
  const accept = acceptance.getByRole("button", { name: ACCEPT });
  await expect(accept).toBeEnabled();
  expect(mainSubject(seeded.project)).toBe("Create Trellis project");
  await page.screenshot({ path: testInfo.outputPath("operator.png") });

  await accept.click();
  const revisionLink = acceptance.getByRole("link", { name: "Main revision 1" });
  await expect(revisionLink).toBeVisible();
  await revisionLink.click();
  await expect(page).toHaveURL(/\/main\/revisions\/1$/);
  expect(mainSubject(seeded.project)).toBe(`Main revision 1: result ${seeded.attemptId}`);

  // The studio restarts and the revision is read again from Main with the image the attempt retained.
  await studio.restart();
  await page.goto(`${studio.url}/main/revisions/1`);
  const revision = page.getByRole("region", { name: "Main revision 1" });
  await expect(revision.getByRole("heading", { name: "Main revision 1" })).toBeVisible();
  await expect(revision.getByRole("listitem").filter({ hasText: CHECK })).toBeVisible();
  const picture = revision.getByRole("img", { name: "Output 1" });
  await expect(picture).toBeVisible();
  await expect.poll(() => picture.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
  expect((await imageBytes(page, (await picture.getAttribute("src"))!)).equals(image!)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("accepted.png") });
});

test("a result whose retained image was removed says so and can still be accepted", async ({ page, studio }, testInfo) => {
  const seeded = seedUnverifiedResult(join(studio.scratch, "lighthouse"), { retainImage: false });
  await openProject(page, studio.url, seeded.project);
  await page.goto(`${studio.url}/results/${seeded.attemptId}`);

  const result = page.getByRole("region", { name: "Result" });
  await expect(result.getByText("Image unavailable")).toBeVisible();
  await expect(result.getByRole("img", { name: "Output 1" })).toHaveCount(0);
  const acceptance = page.getByRole("region", { name: "Acceptance" });
  const warnings = acceptance.getByRole("region", { name: "Warnings" });
  await expect(warnings.getByText(WARNING)).toBeVisible();
  await expect(warnings.getByText(UNAVAILABLE)).toBeVisible();
  const accept = acceptance.getByRole("button", { name: ACCEPT });
  await expect(accept).toBeEnabled();
  await page.screenshot({ path: testInfo.outputPath("operator.png") });

  await accept.click();
  await acceptance.getByRole("link", { name: "Main revision 1" }).click();
  await expect(page).toHaveURL(/\/main\/revisions\/1$/);
  expect(mainSubject(seeded.project)).toBe(`Main revision 1: result ${seeded.attemptId}`);

  await studio.restart();
  await page.goto(`${studio.url}/main/revisions/1`);
  const revision = page.getByRole("region", { name: "Main revision 1" });
  await expect(revision.getByRole("listitem").filter({ hasText: CHECK })).toBeVisible();
  await expect(revision.getByText("Image unavailable")).toBeVisible();
  await expect(revision.getByRole("img", { name: "Output 1" })).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath("accepted.png") });
});
