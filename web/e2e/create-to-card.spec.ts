import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "./studio";

// A 1x1 picture the browser can decode.
const PIXEL_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64");

test.use({ viewport: { width: 1440, height: 900 } });

test("the operator edits and approves a change, watches it run and reopens the result", async ({ page, studio }) => {
  writeFileSync(join(studio.fakeClo, "script.json"), JSON.stringify({ change: [{ do: "hold" }, { do: "commit" }] }));
  await page.goto(studio.url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(join(studio.scratch, "lighthouse"));
  await expect(page.getByRole("textbox", { name: "Project name" })).toHaveValue("lighthouse");
  await expect(page.getByRole("combobox", { name: "Plugin" })).toHaveValue("example-image");
  await page.getByRole("button", { name: "Create project" }).click();

  const conversation = page.getByRole("complementary", { name: "Conversation" });
  const instruction = "Draw a lighthouse at dusk";
  const edited = "Draw a lighthouse at dawn";
  await conversation.getByLabel("Attach files").setInputFiles({ name: "lighthouse.png", mimeType: "image/png", buffer: PIXEL_PNG });
  await conversation.getByRole("textbox", { name: "Message" }).fill(instruction);
  await conversation.getByRole("button", { name: "Send" }).click();

  const draft = page.getByRole("region", { name: "Open card" });
  const change = draft.getByRole("textbox", { name: "What to change" });
  await expect(change).toHaveValue(instruction);
  await draft.getByRole("combobox", { name: /Input for lighthouse/ }).selectOption("reference_image");
  await change.fill(edited);
  await draft.getByRole("button", { name: "Approve & Go" }).click();
  await expect(draft.getByText(/^Working,/)).toBeVisible();
  await expect(change).toBeDisabled();
  writeFileSync(join(studio.fakeClo, "release"), "");

  const card = page.getByRole("article", { name: edited });
  await expect(draft).toHaveCount(0);
  await expect(card.getByRole("img")).toBeVisible();
  await page.reload();
  await expect(card.getByRole("img")).toHaveJSProperty("complete", true);
  expect(await card.getByRole("img").evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
});
