import { expect, test } from "./demo";

test.use({ viewport: { width: 1366, height: 768 } });

/*
 * Approving a first render and choosing an earlier result as Main 1 in the launched demo (#327), at a common laptop size. Authored with
 * the slice design and first run by the independent reviewer. The vocabulary is that of `web/src/demo/FirstResult.test.tsx`. What only a
 * browser can show is checked here: that the primary action and the cost summary are on screen without hunting, that the pictures decode
 * and respond to the choices, that the result's picture is shown once and large enough to judge, that the Main workspace holds a usable
 * strip of results, and that nothing but the demo's own files is requested.
 */

const ROLES = ["Composition", "Palette", "Texture"] as const;

test("the operator approves two versions, chooses the earlier as Main 1 and finds both again after a refresh", async ({ page, demo }, info) => {
  const origin = new URL(demo.url).origin;
  const requested: URL[] = [];
  page.on("request", (request) => requested.push(new URL(request.url())));

  await page.goto(demo.url);
  await page.getByRole("textbox", { name: "Project title" }).fill("Harbor lights");
  await page.getByRole("button", { name: "Start project" }).click();
  await page.getByRole("button", { name: /example/i }).click();
  await page.getByRole("button", { name: "Send" }).click();

  const groups = ROLES.map((role) => page.getByRole("radiogroup", { name: new RegExp(role, "i") }));
  for (const group of groups) await expect(group).toBeVisible();
  const preview = page.getByRole("img", { name: /expected output/i });
  const grain = page.getByRole("spinbutton", { name: /grain/i }).or(page.getByRole("slider", { name: /grain/i }));
  const approve = page.getByRole("button", { name: /approve/i });
  await expect(approve).toHaveCount(0);

  // The three images are parallel inputs: nothing presents them as an ordered chain or with arrows between them.
  await expect(page.getByRole("list").filter({ hasText: /composition/i }).filter({ hasText: /palette/i }).filter({ hasText: /texture/i })).toHaveCount(0);
  await expect(page.getByText(/→|➜|⟶/).filter({ visible: true })).toHaveCount(0);

  // The preview is a picture of the choices: each input changes it.
  const source = () => preview.evaluate((image: HTMLImageElement) => image.currentSrc || image.src);
  const widths = () => preview.evaluate((image: HTMLImageElement) => image.naturalWidth);
  await groups[0]!.getByRole("radio").nth(0).check();
  await groups[1]!.getByRole("radio").nth(0).check();
  await groups[2]!.getByRole("radio").nth(0).check();
  const base = await source();
  expect(await widths()).toBeGreaterThan(0);
  await groups[0]!.getByRole("radio").nth(1).check();
  expect(await source()).not.toBe(base);
  await groups[0]!.getByRole("radio").nth(0).check();
  expect(await source()).toBe(base);

  // Laptop layout: choosing, the picture, the cost summary and the primary action are on one screen with no sideways scrolling.
  const seedPolicy = page.getByRole("radiogroup", { name: /seed/i });
  if (await seedPolicy.count()) await seedPolicy.getByRole("radio", { name: /^(?!.*(random|draw))/i }).first().check();
  await page.getByRole("spinbutton", { name: /seed/i }).fill("0");
  await expect(approve).toBeVisible();
  const review = page.getByRole("region", { name: /will run/i });
  await expect(review).toContainText(/\b1 render\b/);
  const fits = async (locator: typeof approve) => {
    const box = (await locator.boundingBox())!;
    return box.y >= 0 && box.y + box.height <= 768 && box.x >= 0 && box.x + box.width <= 1366;
  };
  expect(await fits(approve)).toBe(true);
  expect(await fits(preview)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await info.attach("draft ready to approve", { body: await page.screenshot(), contentType: "image/png" });

  // Approving leaves the operator on a result whose picture is shown once, is large enough to judge and decodes.
  await approve.click();
  const result = page.getByRole("region", { name: "Result" });
  const firstPicture = result.getByRole("img", { name: "Output 1" });
  await expect(firstPicture).toHaveCount(1);
  await expect(firstPicture).toBeVisible();
  expect(await firstPicture.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  expect((await firstPicture.boundingBox())!.width).toBeGreaterThan(240);
  const firstSource = await firstPicture.evaluate((image: HTMLImageElement) => image.src);
  const firstAddress = new URL(page.url()).pathname;
  expect(firstAddress).toMatch(/^\/results\//);
  await expect(page.locator('a[href^="/main/revisions/"]')).toHaveCount(0);
  await info.attach("first result", { body: await page.screenshot(), contentType: "image/png" });

  // A second version: another sampler, seed and reference.
  await page.getByRole("link", { name: /back to main/i }).click();
  const results = page.getByRole("region", { name: "Results" }).locator('a[href^="/results/"]');
  await expect(results.first()).toBeVisible();
  const sampler = page.getByRole("combobox", { name: /sampler/i });
  const other = await sampler.evaluate((select: HTMLSelectElement) => [...select.options].find((option) => option.value !== select.value)!.value);
  await sampler.selectOption(other);
  await groups[0]!.getByRole("radio").nth(1).check();
  await page.getByRole("spinbutton", { name: /seed/i }).fill("7");
  await approve.click();
  await expect(result.getByRole("img", { name: "Output 1" })).toHaveCount(1);
  expect(await result.getByRole("img", { name: "Output 1" }).evaluate((image: HTMLImageElement) => image.src)).not.toBe(firstSource);
  const secondAddress = new URL(page.url()).pathname;
  expect(secondAddress).toMatch(/^\/results\//);
  expect(secondAddress).not.toBe(firstAddress);

  // The workspace keeps a usable strip of both results, each reachable and visible at laptop size.
  await page.getByRole("link", { name: /back to main/i }).click();
  await expect(results).toHaveCount(2);
  for (const link of await results.all()) {
    await expect(link).toBeVisible();
    const box = (await link.boundingBox())!;
    expect(box.width).toBeGreaterThan(24);
    expect(box.x + box.width).toBeLessThanOrEqual(1366);
  }
  await info.attach("two results in Main's workspace", { body: await page.screenshot(), contentType: "image/png" });

  // The earlier result is chosen explicitly and becomes Main 1; its own picture, not the latest, is Main's.
  await page.locator(`a[href="${firstAddress}"]`).first().click();
  await expect(result.getByRole("img", { name: "Output 1" })).toHaveAttribute("src", firstSource);
  await result.getByRole("button", { name: /accept/i }).click();
  await expect(page.locator('a[href="/main/revisions/1"]').first()).toBeVisible();
  await page.locator('a[href="/main/revisions/1"]').first().click();
  await expect(page.getByRole("img", { name: "Output 1" })).toHaveAttribute("src", firstSource);
  await expect(page.getByRole("link", { name: /source result/i })).toHaveAttribute("href", firstAddress);
  await info.attach("Main revision 1", { body: await page.screenshot(), contentType: "image/png" });

  // A refresh keeps one revision and both results.
  await page.reload();
  await expect(page.getByRole("img", { name: "Output 1" })).toHaveAttribute("src", firstSource);
  await page.getByRole("link", { name: /back to main/i }).click();
  await expect(results.first()).toBeVisible();
  // Count the results the strip lists, not every link to one: Main's workspace and revision link their source results too.
  const distinctResults = async () => [...new Set(await results.evaluateAll((links) => links.map((link) => link.getAttribute("href")!)))].sort();
  await expect.poll(distinctResults).toEqual([firstAddress, secondAddress].sort());
  const revisionLinks = () => page.locator('a[href^="/main/revisions/"]').evaluateAll((links) => [...new Set(links.map((link) => link.getAttribute("href")!))]);
  await expect.poll(revisionLinks).toEqual(["/main/revisions/1"]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  expect(requested.filter((url) => url.origin !== origin && url.protocol.startsWith("http"))).toEqual([]);
  expect(requested.filter((url) => url.pathname.startsWith("/api/"))).toEqual([]);
});
