import { expect, test } from "./demo";

test.use({ viewport: { width: 1440, height: 900 } });

/*
 * The launched demo as an operator meets it: started by `make studio-demo`, opened at the address it prints, with no studio
 * backend anywhere. Names fixed here are those of `web/src/demo/DemoApp.test.tsx`; the populated example is "Rain study".
 */

test("the operator explores the demo in any order, and refresh and reset behave as the session says", async ({ page, demo, context }) => {
  const origin = new URL(demo.url).origin;
  const requested: URL[] = [];
  page.on("request", (request) => requested.push(new URL(request.url())));

  await page.goto(demo.url);
  const banner = page.getByRole("region", { name: "Demo session" });
  await expect(banner).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Project directory" })).toHaveCount(0);

  // The populated example opens in the real workspace; its Main revision leads to the retained result.
  await page.getByRole("list", { name: "Projects" }).getByRole("button", { name: "Rain study" }).click();
  const sidebar = page.getByRole("navigation", { name: "Project sidebar" });
  const workspace = page.getByRole("main");
  await expect(banner).toBeVisible();
  await sidebar.getByRole("link", { name: /^Main/ }).click();
  await page.locator('main a[href^="/results/"]').first().click();

  const result = page.getByRole("region", { name: "Result" });
  const card = result.getByRole("region", { name: "Iteration" });
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Exact identities" }).click();
  const identity = (await card.getByLabel("Identity").textContent()) ?? "";
  expect(identity).not.toBe("");
  const picture = result.getByRole("img", { name: "Output 1" });
  await expect(picture).toHaveCount(1);
  await expect(picture).toBeVisible();
  expect(await picture.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  const [pictureBox, cardBox] = await Promise.all([picture.boundingBox(), card.boundingBox()]);
  expect(pictureBox && cardBox).toBeTruthy();
  expect(pictureBox!.width).toBeGreaterThan(160);
  // The picture belongs to the iteration card and sits above the fold of a laptop viewport.
  await expect(card.getByRole("img", { name: "Output 1" })).toHaveCount(1);
  const viewport = page.viewportSize();
  expect(viewport).toBeTruthy();
  expect(pictureBox!.y).toBeGreaterThanOrEqual(0);
  expect(pictureBox!.y + pictureBox!.height).toBeLessThanOrEqual(viewport!.height);

  // Round 2 laptop layout: the image and its card are inside the workspace, which sits beside the conversation.
  const conversation = page.getByRole("complementary", { name: "Conversation" });
  const [main, thread] = await Promise.all([workspace.boundingBox(), conversation.boundingBox()]);
  expect(main!.x + main!.width).toBeLessThanOrEqual(thread!.x + 1);
  expect(pictureBox!.x + pictureBox!.width).toBeLessThanOrEqual(main!.x + main!.width + 1);

  // The operator changes their mind: a second project, a message, then back to the example by name.
  await sidebar.getByRole("button", { name: "All projects" }).click();
  await page.getByRole("textbox", { name: "Project title" }).fill("Harbor lights");
  await page.getByRole("button", { name: "Start project" }).click();
  await expect(sidebar.getByText("Harbor lights")).toBeVisible();
  await expect(page.locator('a[href^="/results/"], a[href^="/main/revisions/"]')).toHaveCount(0);
  const emptyThread = (await conversation.textContent()) ?? "";
  await page.getByRole("textbox", { name: "Message" }).fill("a quiet harbor at night");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(conversation.getByText("a quiet harbor at night")).toBeVisible();
  // The reply has finished when the thread holds more than the message alone and nothing is left to stop.
  await expect.poll(async () => ((await conversation.textContent()) ?? "").length).toBeGreaterThan(emptyThread.length + "a quiet harbor at night".length);
  await expect(page.getByRole("button", { name: "Stop reply" })).toHaveCount(0);
  const recorded = (await conversation.textContent()) ?? "";

  // Refresh keeps the project, its conversation and then the other project's selected result.
  await page.reload();
  await expect(sidebar.getByText("Harbor lights")).toBeVisible();
  await expect(conversation.getByText("a quiet harbor at night")).toBeVisible();
  await expect(conversation).toHaveText(recorded);
  await sidebar.getByRole("button", { name: "All projects" }).click();
  await page.getByRole("list", { name: "Projects" }).getByRole("button", { name: "Rain study" }).click();
  await page.getByRole("navigation", { name: "Project sidebar" }).getByRole("link", { name: /^Main/ }).click();
  await page.locator('main a[href^="/results/"]').first().click();
  await page.reload();
  await card.getByRole("button", { name: "Exact identities" }).click();
  await expect(card.getByLabel("Identity")).toHaveText(identity);

  // Another tab is another session: it starts from the examples and shares nothing with this one.
  const other = await context.newPage();
  await other.goto(demo.url);
  const otherProjects = other.getByRole("list", { name: "Projects" });
  await expect(otherProjects.getByRole("button", { name: "Rain study" })).toBeVisible();
  await expect(otherProjects.getByRole("button", { name: "Harbor lights" })).toHaveCount(0);
  await other.close();

  await banner.getByRole("button", { name: "Reset demo" }).click();
  const projects = page.getByRole("list", { name: "Projects" });
  await expect(projects.getByRole("button", { name: "Rain study" })).toBeVisible();
  await expect(projects.getByRole("button", { name: "Harbor lights" })).toHaveCount(0);

  // Nothing but the demo's own static files was requested: no backend route and no other origin.
  expect(requested.filter((url) => url.origin !== origin && url.protocol.startsWith("http"))).toEqual([]);
  expect(requested.filter((url) => url.pathname.startsWith("/api/"))).toEqual([]);
});

test("the demo is served on loopback only", async ({ demo }) => {
  const { port } = new URL(demo.url);
  test.skip(demo.externalHosts.length === 0, "This machine has no address other than loopback to try.");
  for (const host of demo.externalHosts) {
    await expect(fetch(`http://${host}:${port}/`, { signal: AbortSignal.timeout(3_000) })).rejects.toThrow();
  }
});
