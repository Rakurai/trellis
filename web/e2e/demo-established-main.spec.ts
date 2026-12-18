import type { Locator, Page } from "@playwright/test";
import { expect, test } from "./demo";

test.use({ viewport: { width: 1366, height: 768 } });

/*
 * Directing, repeating and measuring on established Main in the launched demo (#330), at a common laptop size. Authored with the slice
 * design and first run by the independent reviewer. The vocabulary is that of `web/src/demo/EstablishedMain.test.tsx`, which fixes the
 * behavior. What only a browser can show is checked here: that Main's picture is large and its actions are on screen without hunting,
 * that the tint is really red, that the starting and current pictures sit side by side, that results are counted in Main's Results
 * strip and not by every link to one, and that nothing but the demo's own files is requested.
 */

const MEASURES = 3;

const inView = async (locator: Locator) => {
  const box = (await locator.boundingBox())!;
  return box.y >= 0 && box.y + box.height <= 768 && box.x >= 0 && box.x + box.width <= 1366;
};

/** The share of each picture's colour that is red, drawn as the browser draws it. */
const redShare = (page: Page, sources: string[]) =>
  page.evaluate(async (list) => {
    const shares: number[] = [];
    for (const source of list) {
      const image = new Image();
      image.src = source;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = 160;
      canvas.height = 100;
      const context = canvas.getContext("2d")!;
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
      let red = 0;
      let all = 0;
      for (let index = 0; index < data.length; index += 4) {
        red += data[index]!;
        all += data[index]! + data[index + 1]! + data[index + 2]!;
      }
      shares.push(red / all);
    }
    return shares;
  }, sources);

test("on established Main the operator tries a tint, compares, runs again, measures and survives a failed run, at laptop size", async ({ page, demo }, info) => {
  const origin = new URL(demo.url).origin;
  const requested: URL[] = [];
  page.on("request", (request) => requested.push(new URL(request.url())));
  const noSideways = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  // Main 1, as the first-result journey makes it.
  await page.goto(demo.url);
  await page.getByRole("textbox", { name: "Project title" }).fill("Harbor lights");
  await page.getByRole("button", { name: "Start project" }).click();
  await page.getByRole("button", { name: /example/i }).click();
  await page.getByRole("button", { name: "Send" }).click();
  for (const role of ["Composition", "Palette", "Texture"]) await page.getByRole("radiogroup", { name: new RegExp(role, "i") }).getByRole("radio").first().check();
  const seedPolicy = page.getByRole("radiogroup", { name: /seed/i });
  if (await seedPolicy.count()) await seedPolicy.getByRole("radio", { name: /^(?!.*(random|draw))/i }).first().check();
  await page.getByRole("spinbutton", { name: /seed/i }).fill("0");
  await page.getByRole("button", { name: /approve/i }).click();
  const result = page.getByRole("region", { name: "Result" });
  const start = (await result.getByRole("img", { name: "Output 1" }).getAttribute("src"))!;
  const firstAddress = new URL(page.url()).pathname;
  await result.getByRole("button", { name: /accept/i }).click();
  await expect(page.locator('a[href="/main/revisions/1"]').first()).toBeVisible();

  const strip = page.getByRole("region", { name: "Results" }).locator('a[href^="/results/"]');
  const latestRevision = async () => Math.max(0, ...(await page.locator('a[href^="/main/revisions/"]').evaluateAll((links) => links.map((link) => Number(link.getAttribute("href")!.split("/").pop())))));
  const toMain = async () => {
    const back = page.getByRole("link", { name: /back to main/i });
    if (await back.count()) await back.click();
    await expect(page.getByRole("radiogroup", { name: /composition/i })).toBeVisible();
  };
  await toMain();

  // Main's picture is large and its actions are in view with no hunting or sideways scrolling.
  const central = page.locator(`main img[src="${start}"]`).first();
  await expect(central).toBeVisible();
  expect((await central.boundingBox())!.width).toBeGreaterThan(360);
  const runAgain = page.getByRole("button", { name: /run again/i });
  const tint = page.getByRole("button", { name: /red tint/i });
  expect(await inView(runAgain)).toBe(true);
  expect(await inView(tint)).toBe(true);
  expect(await inView(central)).toBe(true);
  await noSideways();
  await info.attach("established Main", { body: await page.screenshot(), contentType: "image/png" });

  // A tint is tried first; applying it adds one result and one revision.
  await tint.click();
  await expect(strip).toHaveCount(1);
  const apply = page.getByRole("button", { name: /apply and run/i });
  await expect(apply).toBeVisible();
  expect(await inView(apply)).toBe(true);
  await info.attach("tint ready to apply", { body: await page.screenshot(), contentType: "image/png" });
  await apply.click();
  await expect.poll(latestRevision).toBe(2);
  await toMain();
  await expect(strip).toHaveCount(2);
  await expect(apply).toHaveCount(0);

  // The starting and current pictures sit side by side, decoded, and the current one is visibly redder.
  const compared = page.getByRole("region", { name: /compar/i }).getByRole("img");
  await expect(compared).toHaveCount(2);
  const [left, right] = await compared.evaluateAll((images: HTMLImageElement[]) =>
    images.map((image) => ({ ...image.getBoundingClientRect().toJSON(), width: image.naturalWidth, source: image.getAttribute("src")! })),
  );
  expect(left!.width).toBeGreaterThan(0);
  expect(right!.width).toBeGreaterThan(0);
  expect(left!.right <= right!.left || right!.right <= left!.left).toBe(true);
  expect(Math.min(left!.bottom, right!.bottom)).toBeGreaterThan(Math.max(left!.top, right!.top));
  expect(left!.source).toBe(start);
  const [before, after] = await redShare(page, [left!.source, right!.source]);
  expect(after!).toBeGreaterThan(before! + 0.02);
  await noSideways();
  await info.attach("current beside its starting picture", { body: await page.screenshot(), contentType: "image/png" });

  // Running again adds one result and one revision.
  await runAgain.click();
  await expect.poll(latestRevision).toBe(3);
  await toMain();
  await expect(strip).toHaveCount(3);

  // A failed run is kept in the results and Main stays as it was.
  await page.getByRole("checkbox", { name: /fail/i }).check();
  await runAgain.click();
  await expect(strip).toHaveCount(4);
  expect(await latestRevision()).toBe(3);
  await toMain();
  await info.attach("failed run kept beside Main", { body: await page.screenshot(), contentType: "image/png" });

  // Measurements are asked for on the first result, one at a time, and add observations without a render or a revision.
  await page.getByRole("region", { name: "Results" }).locator(`a[href="${firstAddress}"]`).click();
  const card = result.getByRole("region", { name: "Iteration" });
  const observations = card.getByRole("region", { name: "Assessment" }).getByRole("listitem");
  for (let count = 1; count <= MEASURES; count += 1) {
    const request = result.getByRole("button", { name: /measure/i, disabled: false }).first();
    await expect(request).toBeVisible();
    expect(await inView(request)).toBe(true);
    await request.click();
    await expect(observations).toHaveCount(count);
  }
  await expect(strip).toHaveCount(4);
  expect(await latestRevision()).toBe(3);
  await info.attach("three separate measurements", { body: await page.screenshot(), contentType: "image/png" });

  // A refresh keeps the results, the revision and the observations.
  await page.reload();
  await expect(observations).toHaveCount(MEASURES);
  await toMain();
  await expect(strip).toHaveCount(4);
  expect(await latestRevision()).toBe(3);
  await noSideways();

  expect(requested.filter((url) => url.origin !== origin && url.protocol.startsWith("http"))).toEqual([]);
  expect(requested.filter((url) => url.pathname.startsWith("/api/"))).toEqual([]);
});
