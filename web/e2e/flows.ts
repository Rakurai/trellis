import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, type Locator, type Page } from "@playwright/test";
import type { Studio } from "./studio";

/** What the fake `clo` does on its next runs; it reads the file each time it is called. */
export const script = (studio: Studio, steps: object[]) => writeFileSync(join(studio.fakeClo, "script.json"), JSON.stringify({ optimize: steps }));

export const regions = (page: Page) => ({
  sidebar: page.getByRole("navigation", { name: "Project sidebar" }),
  workspace: page.getByRole("main"),
  conversation: page.getByRole("complementary", { name: "Conversation" }),
});

/** Sends a message from the open branch's composer. */
export async function say(conversation: Locator, text: string) {
  await conversation.getByRole("textbox", { name: "Message" }).fill(text);
  await conversation.getByRole("button", { name: "Send" }).click();
}

/** Submits the open card of the open branch and waits until its card has landed. */
export async function submitAndWait(workspace: Locator, cards: number) {
  await workspace.getByRole("region", { name: "Open card" }).getByRole("button", { name: "Submit" }).click();
  await expect(workspace.getByRole("article")).toHaveCount(cards);
  await expect(workspace.getByRole("region", { name: "Open card" })).toHaveCount(0);
}

/** A new project whose Main holds one commit card, made from `request`. */
export async function projectWithOneCard(page: Page, studio: Studio, request: string) {
  const { workspace, conversation } = regions(page);
  await page.goto(studio.url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(join(studio.scratch, "lighthouse"));
  await expect(page.getByRole("combobox", { name: "Plugin" })).toHaveValue("example-image");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(workspace.getByText("What should this workflow do?")).toBeVisible();
  await say(conversation, request);
  await expect(workspace.getByRole("region", { name: "Open card" }).getByText(request)).toBeVisible();
  await submitAndWait(workspace, 1);
}

/** Opens a card's menu and chooses an item. */
export async function fromMenu(workspace: Locator, card: string, item: string) {
  await workspace.getByRole("button", { name: `Actions for ${card}` }).click();
  await workspace.page().getByRole("menuitem", { name: item }).click();
}
