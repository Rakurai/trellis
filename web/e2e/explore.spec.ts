import { join } from "node:path";
import { expect, test } from "./studio";
import { projectWithOneCard, regions, script } from "./flows";

test.use({ viewport: { width: 1440, height: 900 } });

const shoot = (page: import("@playwright/test").Page, name: string) =>
  process.env.SCREENSHOTS ? page.screenshot({ path: join(process.env.SCREENSHOTS, `${name}.png`) }) : Promise.resolve(undefined);

test("the operator explores from a card on a branch named with a slash, sees a failed try, and stops the run", async ({ page, studio }) => {
  const { sidebar, workspace, conversation } = regions(page);
  await projectWithOneCard(page, studio, "Draw a lighthouse at dusk");
  const first = workspace.getByRole("article");
  const title = await first.getByRole("heading").textContent();

  await workspace.getByRole("button", { name: `Actions for ${title}` }).click();
  await expect(page.getByRole("menu")).toBeVisible();
  await page.waitForTimeout(300); // the menu finishes its opening motion
  await shoot(page, "card-menu");
  await expect(page.getByRole("menuitem")).toHaveText(["Branch from here", "Explore from here"]);
  await page.getByRole("menuitem", { name: "Explore from here" }).click();
  const dialog = page.getByRole("dialog", { name: "Explore from here" });
  await dialog.getByRole("textbox", { name: "Branch name" }).fill("try/grain");
  await dialog.getByRole("button", { name: "Make branch" }).click();

  await expect(page).toHaveURL(/\/branch\/try\/grain$/);
  await expect(sidebar.getByRole("link", { name: "try/grain" })).toHaveAttribute("aria-current", "page");
  const composer = conversation.getByRole("textbox", { name: "Message" });
  await expect(composer).toHaveValue(/^Explore from card [0-9a-f]{7}\. I want to try: $/);

  // The first try fails and the second holds until Stop.
  script(studio, [{ do: "abandon", reason: "render_failed", stage: "render" }, { do: "hold" }]);
  await composer.fill(`${await composer.inputValue()}a grainier look`);
  await conversation.getByRole("button", { name: "Send" }).click();
  const open = workspace.getByRole("region", { name: "Open card" });
  await expect(open.getByText("Next experiment")).toBeVisible();
  await expect(open.getByText("A lighthouse stands out clearly")).toBeVisible();
  await open.getByRole("button", { name: "Submit" }).click();

  await expect(open.getByText(/^Working, \d+ s$/)).toBeVisible();
  await expect(open.getByText("1 new card")).toBeVisible();
  await expect(workspace.getByText("Failed try: render failed (stage render, 2 attempts)")).toBeVisible();
  await expect(sidebar.getByRole("link", { name: /try\/grain/ })).toContainText("Running");
  await expect(sidebar.getByRole("button", { name: "Delete branch try/grain" })).toHaveCount(0);

  await open.getByRole("button", { name: "Stop" }).click();
  await expect(open.getByText("Stopped by the operator. 1 new card kept.")).toBeVisible();
  await expect(workspace.getByRole("article")).toHaveCount(2);
  await expect(sidebar.getByRole("button", { name: "Delete branch try/grain" })).toBeVisible();
  await shoot(page, "experiment-failed-try");

  await page.reload();
  await expect(page).toHaveURL(/\/branch\/try\/grain$/);
  await expect(workspace.getByRole("article")).toHaveCount(2);

  // Deleting the open branch asks first and then opens Main.
  await sidebar.getByRole("button", { name: "Delete branch try/grain" }).click();
  await page.getByRole("dialog", { name: "Delete branch try/grain?" }).getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL(/\/branch\/main$/);
  await expect(sidebar.getByRole("link", { name: "try/grain" })).toHaveCount(0);
});
