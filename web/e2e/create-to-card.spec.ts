import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "./studio";

// A 1x1 picture the browser can decode.
const PIXEL_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64");

test.use({ viewport: { width: 1440, height: 900 } });

// SCREENSHOTS=<directory> keeps two pictures of the run for a look at the layout.
const shoot = (page: import("@playwright/test").Page, name: string) =>
  process.env.SCREENSHOTS ? page.screenshot({ path: join(process.env.SCREENSHOTS, `${name}.png`) }) : Promise.resolve(undefined);

test("the operator creates a project, describes a picture, submits the card and sees the commit card", async ({ page, studio }) => {
  // The first try waits until the test lets it go, so the run can be seen while it works.
  writeFileSync(join(studio.fakeClo, "script.json"), JSON.stringify({ optimize: [{ do: "hold" }, { do: "commit", hypothesis: "Draw the lighthouse at dusk", scores: { weighted_blend: 0.62, lighthouse: 0.8 } }] }));

  await page.goto(studio.url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(join(studio.scratch, "lighthouse"));
  // The name follows the folder's; the plugin is the first Optimus lists.
  await expect(page.getByRole("textbox", { name: "Project name" })).toHaveValue("lighthouse");
  await expect(page.getByRole("combobox", { name: "Plugin" })).toHaveValue("example-image");
  await page.getByRole("button", { name: "Create project" }).click();

  const sidebar = page.getByRole("navigation", { name: "Project sidebar" });
  const workspace = page.getByRole("main");
  const conversation = page.getByRole("complementary", { name: "Conversation" });
  await expect(sidebar.getByRole("link", { name: /^main/ })).toHaveAttribute("aria-current", "page");
  await expect(sidebar.getByText("Missing settings: ANTHROPIC_API_KEY")).toBeVisible();
  await expect(workspace.getByText("What should this workflow do?")).toBeVisible();

  // Three columns side by side, inside the viewport.
  const [side, main, thread] = await Promise.all([sidebar, workspace, conversation].map((region) => region.boundingBox()));
  expect(side && main && thread).toBeTruthy();
  expect(side!.x + side!.width).toBeLessThanOrEqual(main!.x + 1);
  expect(main!.x + main!.width).toBeLessThanOrEqual(thread!.x + 1);
  expect(thread!.x + thread!.width).toBeLessThanOrEqual(1440);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);

  await conversation.getByLabel("Attach files").setInputFiles({ name: "lighthouse.png", mimeType: "image/png", buffer: PIXEL_PNG });
  await conversation.getByRole("textbox", { name: "Message" }).fill("Draw a lighthouse at dusk, like the attached picture");
  await conversation.getByRole("button", { name: "Send" }).click();

  const open = workspace.getByRole("region", { name: "Open card" });
  await expect(open.getByText("Draw a lighthouse at dusk, like the attached picture")).toBeVisible();
  await expect(open.getByText("A lighthouse stands out clearly")).toBeVisible();
  await expect(open.getByText("input/pose-1.png")).toBeVisible();
  await expect(conversation.getByText("I wrote the card for you to submit.")).toBeVisible();
  await shoot(page, "draft-card");

  await open.getByRole("button", { name: "Submit" }).click();
  await expect(open.getByText(/^Working, \d+ s$/)).toBeVisible();
  await expect(sidebar.getByText("Running")).toBeVisible();
  writeFileSync(join(studio.fakeClo, "release"), "");

  const card = workspace.getByRole("article");
  await expect(card).toHaveCount(1);
  await expect(open).toHaveCount(0);
  await expect(sidebar.getByText("Running")).toHaveCount(0);
  await expect(card.getByText("Weighted blend 0.62 · Lighthouse 0.8")).toBeVisible();
  const image = card.getByRole("img");
  await expect(image).toBeVisible();
  expect(await image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
  await card.getByRole("button", { name: /Details/ }).click();
  await expect(card.getByText("Draw the lighthouse at dusk")).toBeVisible();
  await expect(card.getByText(/lighthouse stands out clearly/).first()).toBeVisible();
  await card.getByRole("button", { name: /Details/ }).click();
  await shoot(page, "commit-card");

  await page.reload();
  await expect(workspace.getByRole("article")).toHaveCount(1);
});
