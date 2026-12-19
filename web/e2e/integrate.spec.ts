import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "./studio";
import { fromMenu, projectWithOneCard, regions, say, submitAndWait } from "./flows";

test.use({ viewport: { width: 1440, height: 900 } });

const shoot = (page: import("@playwright/test").Page, name: string) =>
  process.env.SCREENSHOTS ? page.screenshot({ path: join(process.env.SCREENSHOTS, `${name}.png`) }) : Promise.resolve(undefined);

test("the operator integrates a card from a branch into Main and approves it", async ({ page, studio }) => {
  const { sidebar, workspace, conversation } = regions(page);
  await projectWithOneCard(page, studio, "Draw a lighthouse at dusk");
  const base = await workspace.getByRole("article").getByRole("heading").textContent();

  // A side branch with a card of its own.
  await fromMenu(workspace, base!, "Branch from here");
  await page.getByRole("dialog", { name: "Branch from here" }).getByRole("textbox", { name: "Branch name" }).fill("side");
  await page.getByRole("button", { name: "Make branch" }).click();
  await expect(page).toHaveURL(/\/branch\/side$/);
  await say(conversation, "Add film grain");
  await expect(workspace.getByRole("region", { name: "Open card" }).getByText("Add film grain")).toBeVisible();
  await submitAndWait(workspace, 2);

  const grain = workspace.getByRole("article").last();
  const grainTitle = await grain.getByRole("heading").textContent();
  await fromMenu(workspace, grainTitle!, "Integrate into Main");
  const dialog = page.getByRole("dialog", { name: "Integrate into Main" });
  await expect(dialog.getByRole("textbox", { name: "Branch name" })).toHaveValue(/^integrate-[0-9a-f]{7}$/);
  await dialog.getByRole("button", { name: "Start integration" }).click();

  const bar = workspace.getByText(/This branch brings card [0-9a-f]{7}, .* into Main/);
  await expect(bar).toBeVisible();
  await expect(sidebar.getByRole("link", { name: /^integrate-[0-9a-f]{7}/ })).toContainText("Integration");
  await expect(conversation.getByText(/^Integrate card [0-9a-f]{7} into Main$/)).toBeVisible();
  await expect(conversation.getByText("I wrote the card for you to submit.").last()).toBeVisible();
  await expect(workspace.getByRole("button", { name: "Approve" })).toHaveCount(0);

  const open = workspace.getByRole("region", { name: "Open card" });
  await expect(open.getByText("Next experiment")).toBeVisible();
  await open.getByRole("button", { name: "Submit" }).click();
  await expect(workspace.getByRole("article")).toHaveCount(2);
  await expect(workspace.getByText("Adds this branch's result to Main as one card and removes the branch.")).toBeVisible();
  await shoot(page, "integration-approve");

  await workspace.getByRole("button", { name: "Approve" }).click();
  await expect(page).toHaveURL(/\/branch\/main$/);
  await expect(workspace.getByRole("article")).toHaveCount(2);
  await expect(sidebar.getByRole("link", { name: /integrate-/ })).toHaveCount(0);

  const calls = readFileSync(join(studio.fakeClo, "calls.jsonl"), "utf8").split("\n").filter(Boolean).map((line) => JSON.parse(line).argv.join(" "));
  expect(calls.some((call) => /^integrate --branch integrate-[0-9a-f]{7} --into main /.test(call))).toBe(true);
});
