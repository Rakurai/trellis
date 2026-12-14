import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 900 } });

test("the operator creates a project and sees an empty Main and an empty Integration thread", async ({
  page,
  studio,
}) => {
  await page.goto(studio.url);

  const directory = page.getByRole("textbox", { name: "Project directory" });
  await expect(directory).toHaveValue(join(studio.home, "trellis-projects", "my-project"));
  await directory.fill(join(studio.scratch, "lighthouse"));
  await page.getByRole("button", { name: "Create project" }).click();

  const sidebar = page.getByRole("navigation", { name: "Project sidebar" });
  const workspace = page.getByRole("main");
  const conversation = page.getByRole("complementary", { name: "Conversation" });

  await expect(sidebar.getByText("lighthouse")).toBeVisible();
  await expect(sidebar.getByRole("link", { name: "Integration" })).toBeVisible();
  await expect(workspace.getByText("Main · empty")).toBeVisible();
  await expect(conversation.getByRole("heading", { name: "Integration" })).toBeVisible();
  await expect(conversation.getByText("No messages yet")).toBeVisible();
  await expect(page.getByRole("button", { name: "Create project" })).toHaveCount(0);

  // Round 2 laptop layout: sidebar, workspace and conversation side by side, inside the viewport.
  const [side, main, thread] = await Promise.all([sidebar, workspace, conversation].map((region) => region.boundingBox()));
  expect(side && main && thread).toBeTruthy();
  expect(side!.x).toBeGreaterThanOrEqual(0);
  expect(side!.x + side!.width).toBeLessThanOrEqual(main!.x + 1);
  expect(main!.x + main!.width).toBeLessThanOrEqual(thread!.x + 1);
  expect(thread!.x + thread!.width).toBeLessThanOrEqual(1440);
  expect(main!.width).toBeGreaterThan(thread!.width);
  for (const box of [side!, main!, thread!]) {
    expect(box.y + box.height).toBeLessThanOrEqual(900);
  }
  const overflow = await page.evaluate(() => ({
    horizontal: document.documentElement.scrollWidth > window.innerWidth,
    vertical: document.documentElement.scrollHeight > window.innerHeight,
  }));
  expect(overflow).toEqual({ horizontal: false, vertical: false });

  await page.reload();
  await expect(workspace.getByText("Main · empty")).toBeVisible();
});

test("creating in a directory that holds files tells the operator and leaves the files unchanged", async ({
  page,
  studio,
}) => {
  const occupied = join(studio.scratch, "occupied");
  await mkdir(occupied, { recursive: true });
  const bytes = Buffer.from([0, 1, 2, 255, 10]);
  await writeFile(join(occupied, "notes.bin"), bytes);

  await page.goto(studio.url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(occupied);
  await page.getByRole("button", { name: "Create project" }).click();

  const alert = page.getByRole("alert");
  await expect(alert).toContainText("already contains files");
  await expect(alert).toContainText("different directory");
  await expect(page.getByText("Main · empty")).toHaveCount(0);
  expect(await readFile(join(occupied, "notes.bin"))).toEqual(bytes);

  await page.getByRole("textbox", { name: "Project directory" }).fill(join(studio.scratch, "fresh"));
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
});
