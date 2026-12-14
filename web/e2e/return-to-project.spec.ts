import { execFileSync } from "node:child_process";
import { mkdir, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { type Page } from "@playwright/test";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 900 } });

const gitEnvironment = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" };

async function makeProject(directory: string): Promise<void> {
  await mkdir(directory, { recursive: true });
  const git = (...args: string[]) =>
    execFileSync("git", ["-C", directory, "-c", "user.name=t", "-c", "user.email=t@example.com", ...args], {
      env: gitEnvironment,
      stdio: "ignore",
    });
  git("init", "--initial-branch=main");
  await writeFile(join(directory, "trellis-project.json"), '{"format": 1}\n');
  git("add", "trellis-project.json");
  git("commit", "--message", "Create Trellis project");
}

async function createProject(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
}

async function expectProjectAtIntegration(page: Page, name: string): Promise<void> {
  await expect(page.getByRole("navigation", { name: "Project sidebar" }).getByText(name)).toBeVisible();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Conversation" }).getByText("No messages yet")).toBeVisible();
  expect(new URL(page.url()).pathname).toBe("/integration");
}

test("closing the browser and restarting the studio return to the same project and location", async ({
  browser,
  studio,
}) => {
  const first = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await createProject(await first.newPage(), studio.url, join(studio.scratch, "lighthouse"));
  await first.close();

  const fresh = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await fresh.newPage();
  await page.goto(studio.url);
  await expectProjectAtIntegration(page, "lighthouse");
  await fresh.close();

  await studio.restart();
  const restarted = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const afterRestart = await restarted.newPage();
  await afterRestart.goto(studio.url);
  await expectProjectAtIntegration(afterRestart, "lighthouse");
  await afterRestart.goto(`${studio.url}/integration`);
  await expectProjectAtIntegration(afterRestart, "lighthouse");
  await restarted.close();
});

test("a project path given at startup opens instead of the recorded project", async ({ page, studio }) => {
  await createProject(page, studio.url, join(studio.scratch, "recorded"));
  const given = join(studio.scratch, "given");
  await makeProject(given);

  await studio.restart(given);
  await page.goto(studio.url);

  await expectProjectAtIntegration(page, "given");
});

test("a recorded project whose directory is gone is reported, never shown as empty, and the choices remain", async ({
  page,
  studio,
}) => {
  const recorded = join(studio.scratch, "recorded");
  await createProject(page, studio.url, recorded);
  const other = join(studio.scratch, "other");
  await makeProject(other);
  await rm(recorded, { recursive: true });

  await studio.restart();
  await page.goto(studio.url);

  await expect(page.getByRole("alert")).toContainText(recorded);
  await expect(page.getByRole("alert")).toContainText("does not exist");
  await expect(page.getByText("Main · empty")).toHaveCount(0);
  await page.getByRole("tab", { name: "Open a project" }).click();
  await page.getByRole("textbox", { name: "Project directory" }).fill(other);
  await page.getByRole("button", { name: "Open project" }).click();
  await expectProjectAtIntegration(page, "other");
});

test("an address naming no location says so in words", async ({ page, studio }) => {
  await createProject(page, studio.url, join(studio.scratch, "lighthouse"));

  await page.goto(`${studio.url}/nowhere`);

  await expect(page.getByRole("main").getByText(/no location/i)).toBeVisible();
  await expect(page.getByRole("main").getByText("Main · empty")).toHaveCount(0);
  await page.getByRole("main").getByRole("link", { name: "Integration" }).click();
  await expectProjectAtIntegration(page, "lighthouse");
});

test("each panel collapses and expands, at the board widths, and the status stays in words", async ({
  page,
  studio,
}, testInfo) => {
  await createProject(page, studio.url, join(studio.scratch, "lighthouse"));
  const sidebar = page.getByRole("navigation", { name: "Project sidebar" });
  const conversation = page.getByRole("complementary", { name: "Conversation" });
  const width = async (region: typeof sidebar) => Math.round((await region.boundingBox())?.width ?? 0);
  const capture = async (name: string) =>
    testInfo.attach(name, { body: await page.screenshot(), contentType: "image/png" });

  expect([await width(sidebar), await width(conversation)]).toEqual([232, 360]);
  await capture("sidebar expanded, conversation expanded");

  await sidebar.getByRole("button", { name: "Collapse sidebar" }).click();
  expect(await width(sidebar)).toBeLessThan(80);
  expect(await width(conversation)).toBe(360);
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
  await capture("sidebar collapsed, conversation expanded");

  await conversation.getByRole("button", { name: "Hide conversation" }).click();
  expect(await width(conversation)).toBeLessThan(80);
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
  await capture("sidebar collapsed, conversation collapsed");

  await sidebar.getByRole("button", { name: "Expand sidebar" }).click();
  expect(await width(sidebar)).toBe(232);
  await capture("sidebar expanded, conversation collapsed");

  await conversation.getByRole("button", { name: "Show conversation" }).click();
  expect(await width(conversation)).toBe(360);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
});
