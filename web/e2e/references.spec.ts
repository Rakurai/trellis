import { join } from "node:path";
import { type Page } from "@playwright/test";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 900 } });

const pixel = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
  "base64",
);

async function createProject(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
}

test("an attached reference with its purpose is still there, with its media, after the studio restarts", async ({
  page,
  studio,
}) => {
  await createProject(page, studio.url, join(studio.scratch, "lighthouse"));
  const references = page.getByRole("region", { name: "References" });
  await references.getByLabel("Reference image").setInputFiles({ name: "pose.png", mimeType: "image/png", buffer: pixel });
  await references.getByRole("textbox", { name: "Purpose" }).fill("lighthouse outline");
  await references.getByLabel("Role").selectOption("palette");
  await references.getByRole("button", { name: "Attach reference" }).click();
  await expect(references.getByRole("listitem").getByText("lighthouse outline", { exact: true })).toBeVisible();
  await expect(references.getByRole("listitem").getByRole("combobox", { name: "Role of pose.png" })).toHaveValue("palette");

  await studio.restart();
  await page.goto(studio.url);

  const reopened = page.getByRole("region", { name: "References" }).getByRole("listitem");
  await expect(reopened.getByText("lighthouse outline", { exact: true })).toBeVisible();
  await expect(reopened.getByRole("combobox", { name: "Role of pose.png" })).toHaveValue("palette");
  await expect(reopened.getByRole("img", { name: "pose.png" })).toBeVisible();
  const loaded = await reopened.getByRole("img", { name: "pose.png" }).evaluate((image: HTMLImageElement) => image.naturalWidth);
  expect(loaded).toBe(1);

  await reopened.getByRole("combobox", { name: "Role of pose.png" }).selectOption("texture");
  await expect(reopened.getByRole("combobox", { name: "Role of pose.png" })).toHaveValue("texture");

  await studio.restart();
  await page.goto(studio.url);

  const again = page.getByRole("region", { name: "References" }).getByRole("listitem");
  await expect(again.getByRole("combobox", { name: "Role of pose.png" })).toHaveValue("texture");
  await expect(again.getByText("lighthouse outline", { exact: true })).toBeVisible();
});
