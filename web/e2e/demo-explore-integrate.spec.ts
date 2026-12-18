import type { Locator, Page } from "@playwright/test";
import { expect, test } from "./demo";

test.use({ viewport: { width: 1440, height: 900 } });

/*
 * Exploring an earlier Main revision and bringing one finding back to current Main in the launched demo (#333), at 1440 × 900 with
 * the sidebar and the conversation open. Authored with the slice design and first run by the independent reviewer. The vocabulary is
 * that of `web/src/demo/Explore.test.tsx` and `Integrate.test.tsx`, which fix the behavior, here driven by the demo's own clock at
 * its own pace. What only a browser can show is checked here: that the chosen picture, what it is and the next action are on screen
 * together, that the glass finding looks different from the rain and later cards and from Main, that a selected, a running and an
 * accepted card are visibly told apart, that arrivals leave the selection, the scroll position and the discussion alone, that
 * provenance stays behind a disclosure, and that nothing but the demo's own files is requested.
 */

const WIDTH = 1440;
const HEIGHT = 900;
const ARRIVAL = 30_000;
/** A mean difference per colour channel, out of 255, below which two pictures would not read as different effects. */
const VISIBLY_DIFFERENT = 6;

const inView = async (locator: Locator) => {
  const box = (await locator.boundingBox())!;
  return box.y >= 0 && box.y + box.height <= HEIGHT && box.x >= 0 && box.x + box.width <= WIDTH;
};

/** How far apart two pictures are as the browser draws them: the mean difference per colour channel, out of 255. */
const difference = (page: Page, first: string, second: string) =>
  page.evaluate(
    async ([one, other]) => {
      const read = async (source: string) => {
        const image = new Image();
        image.src = source;
        await image.decode();
        const canvas = document.createElement("canvas");
        canvas.width = 160;
        canvas.height = 100;
        const context = canvas.getContext("2d")!;
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        return context.getImageData(0, 0, canvas.width, canvas.height).data;
      };
      const [x, y] = [await read(one!), await read(other!)];
      let total = 0;
      for (let index = 0; index < x.length; index += 4) total += Math.abs(x[index]! - y[index]!) + Math.abs(x[index + 1]! - y[index + 1]!) + Math.abs(x[index + 2]! - y[index + 2]!);
      return total / ((x.length / 4) * 3);
    },
    [first, second] as const,
  );

/** What a card looks like to the eye: the properties that change when it is selected or accepted. */
const look = (card: Locator) =>
  card.evaluate((element) => {
    const style = getComputedStyle(element);
    return [style.borderTopColor, style.borderTopWidth, style.backgroundColor, style.boxShadow, style.outlineColor, style.outlineWidth].join("|");
  });

test("a finding is explored from Main 2, adapted to Main 3 and accepted as Main 4, at laptop size", async ({ page, demo }, info) => {
  const origin = new URL(demo.url).origin;
  const requested: URL[] = [];
  page.on("request", (request) => requested.push(new URL(request.url())));
  const noSideways = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const shot = async (name: string) => info.attach(name, { body: await page.screenshot(), contentType: "image/png" });

  // Main 1, then a red tint (Main 2), then Texture removed by asking (Main 3).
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
  await page.getByRole("region", { name: "Result" }).getByRole("button", { name: /accept/i }).click();
  await expect(page.locator('a[href="/main/revisions/1"]').first()).toBeVisible();

  const strip = page.getByRole("region", { name: "Results" }).locator('a[href^="/results/"]');
  const latestRevision = async () => Math.max(0, ...(await page.locator('a[href^="/main/revisions/"]').evaluateAll((links) => links.map((link) => Number(link.getAttribute("href")!.split("/").pop())))));
  const toMain = async () => {
    const back = page.getByRole("link", { name: /back to main/i });
    if (await back.count()) await back.click();
    await expect(page.getByRole("radiogroup", { name: /composition/i })).toBeVisible();
  };
  await toMain();
  await page.getByRole("button", { name: /red tint/i }).click();
  await page.getByRole("button", { name: /apply and run/i }).click();
  await expect.poll(latestRevision).toBe(2);
  await expect(strip).toHaveCount(2);
  const mainTwo = (await strip.nth(1).getAttribute("href"))!;
  const conversation = page.getByRole("complementary", { name: "Conversation" });
  await conversation.getByRole("textbox", { name: "Message" }).fill("Remove the Texture.");
  await conversation.getByRole("button", { name: "Send" }).click();
  await page.getByRole("button", { name: /apply and run/i }).click();
  await expect.poll(latestRevision).toBe(3);
  await expect(strip).toHaveCount(3);
  await expect(page.getByRole("radiogroup", { name: /texture/i })).toHaveCount(0);
  const mainThree = (await page.getByRole("img", { name: /^main revision 3$/i }).first().getAttribute("src"))!;

  // Branching from Main 2 opens an idle fork: its picture, its origin and its brief are on one laptop screen, and nothing has run.
  await strip.nth(1).click();
  await page.getByRole("region", { name: "Result" }).getByRole("button", { name: "Branch from here" }).click();
  const brief = page.getByRole("region", { name: /brief/i });
  await expect(brief).toBeVisible();
  const approveExploration = brief.getByRole("button", { name: /approve/i });
  expect(await inView(approveExploration)).toBe(true);
  await expect(page.getByRole("main").locator(`a[href="${mainTwo}"]`).first()).toBeVisible();
  await expect(page.getByRole("link", { name: /demo-[a-z0-9]+-\d/ })).toHaveCount(0);
  const cards = page.getByRole("region", { name: /exploration results/i }).locator("button[aria-pressed]");
  await expect(cards).toHaveCount(0);
  await noSideways();
  await shot("idle fork with its brief");

  // Approving brings iterations in runs, with progress and a way to stop.
  await approveExploration.click();
  const progress = page.getByRole("region", { name: /progress/i });
  await expect(progress).toBeVisible();
  const stop = page.getByRole("main").getByRole("button", { name: /stop/i });
  await expect(stop).toBeVisible();
  const glass = cards.filter({ hasText: /glass/i, hasNotText: /rain/i }).first();
  await expect(glass).toBeVisible({ timeout: ARRIVAL });
  await glass.click();
  await expect(glass).toHaveAttribute("aria-pressed", "true");
  const selected = page.getByRole("region", { name: /selected result/i });
  const glassPicture = (await selected.getByRole("img", { name: "Output 1" }).getAttribute("src"))!;
  expect(await inView(selected.getByRole("img", { name: "Output 1" }))).toBe(true);
  expect((await selected.getByRole("img", { name: "Output 1" }).boundingBox())!.width).toBeGreaterThan(300);
  const comparison = page.getByRole("region", { name: /compar/i }).getByRole("img");
  await expect(comparison).toHaveCount(2);

  // While later results arrive, the selection, its comparison, the scroll position and the discussion stay where the operator left them.
  await conversation.getByRole("textbox", { name: "Message" }).fill("How strong is the glass?");
  await conversation.getByRole("button", { name: "Send" }).click();
  await expect(conversation).toContainText("How strong is the glass?");
  const scrolled = await page.getByRole("main").evaluate((main) => {
    const holder = [main, ...main.querySelectorAll<HTMLElement>("*")].find((each) => each.scrollHeight > each.clientHeight + 40 && ["auto", "scroll"].includes(getComputedStyle(each).overflowY)) as HTMLElement | undefined;
    if (!holder) return null;
    holder.scrollTop = 40;
    holder.setAttribute("data-held", "true");
    return holder.scrollTop;
  });
  const arrived = await cards.count();
  await expect.poll(() => cards.count(), { timeout: ARRIVAL }).toBeGreaterThan(arrived);
  await expect(glass).toHaveAttribute("aria-pressed", "true");
  expect(await selected.getByRole("img", { name: "Output 1" }).getAttribute("src")).toBe(glassPicture);
  await expect(comparison).toHaveCount(2);
  await expect(conversation).toContainText("How strong is the glass?");
  if (scrolled !== null) expect(await page.locator('[data-held="true"]').evaluate((holder) => holder.scrollTop)).toBe(scrolled);

  // A selected card, one still waiting and the running work look different from each other; status is in words as well.
  const other = cards.nth((await cards.count()) - 1);
  expect(await look(glass)).not.toBe(await look(other));
  await expect(progress).toContainText(/\d/);
  await shot("exploration under way, glass selected");

  // Once it has finished the glass finding differs visibly from the rain card, the later ones and Main 2's own picture.
  await expect(stop).toHaveCount(0, { timeout: ARRIVAL * 2 });
  const count = await cards.count();
  expect(count).toBeGreaterThanOrEqual(4);
  const pictures: string[] = [];
  for (let index = 0; index < count; index += 1) {
    await cards.nth(index).click();
    pictures.push((await selected.getByRole("img", { name: "Output 1" }).getAttribute("src"))!);
  }
  for (const picture of pictures) if (picture !== glassPicture) expect(await difference(page, glassPicture, picture)).toBeGreaterThan(VISIBLY_DIFFERENT);
  await glass.click();
  const [startPicture] = (await comparison.evaluateAll((images) => images.map((image) => image.getAttribute("src")!))).filter((source) => source !== glassPicture);
  expect(await difference(page, glassPicture, startPicture!)).toBeGreaterThan(VISIBLY_DIFFERENT);
  await expect(page.getByText(/demo-bytes:/).locator("visible=true")).toHaveCount(0);
  await noSideways();
  await shot("exploration finished");

  // Integration opens without running, beside current Main 3, with glass alone chosen though the evidence shows rain too.
  await cards.filter({ hasText: /rain/i }).filter({ hasText: /glass/i }).first().click();
  const adapt = selected.getByRole("button", { name: /adapt/i });
  expect(await inView(adapt)).toBe(true);
  await adapt.click();
  const source = page.getByRole("region", { name: /^source/i });
  const current = page.getByRole("region", { name: /current main/i });
  await expect(source).toBeVisible();
  const [sourceBox, currentBox] = [(await source.boundingBox())!, (await current.boundingBox())!];
  expect(sourceBox.x + sourceBox.width <= currentBox.x + 1 || currentBox.x + currentBox.width <= sourceBox.x + 1).toBe(true);
  expect(await current.getByRole("img").first().getAttribute("src")).toBe(mainThree);
  await expect(source.getByRole("checkbox", { name: /glass/i })).toBeChecked();
  await expect(source.getByRole("checkbox", { name: /rain/i })).not.toBeChecked();
  const adaptation = page.getByRole("region", { name: /adaptation/i });
  const approveAdaptation = adaptation.getByRole("button", { name: /approve/i });
  expect(await inView(approveAdaptation)).toBe(true);
  await expect(page.getByRole("region", { name: /candidates/i }).locator("button[aria-pressed]")).toHaveCount(0);
  await noSideways();
  await shot("Integration beside current Main");

  // Approval starts a fresh session whose candidates keep the tint on two inputs and are compared with Main 3.
  await approveAdaptation.click();
  const candidates = page.getByRole("region", { name: /candidates/i }).locator("button[aria-pressed]");
  await expect.poll(() => candidates.count(), { timeout: ARRIVAL }).toBeGreaterThanOrEqual(1);
  await expect(stop).toHaveCount(0, { timeout: ARRIVAL * 2 });
  const adapted = await candidates.count();
  expect(adapted).toBeGreaterThanOrEqual(3);
  await candidates.first().click();
  const candidatePicture = (await selected.getByRole("img", { name: "Output 1" }).getAttribute("src"))!;
  expect(await difference(page, candidatePicture, mainThree)).toBeGreaterThan(VISIBLY_DIFFERENT);
  expect(await comparison.evaluateAll((images) => images.map((image) => image.getAttribute("src")!).sort())).toEqual([mainThree, candidatePicture].sort());
  const accept = selected.getByRole("button", { name: /accept/i });
  expect(await inView(accept)).toBe(true);
  expect(await look(candidates.first())).not.toBe(await look(candidates.nth(1)));
  await shot("candidates, first selected");

  // Accepting an earlier candidate returns to Main, now at revision 4, with its controls ready.
  await accept.click();
  await expect(page.getByRole("radiogroup", { name: /composition/i })).toBeVisible();
  await expect.poll(latestRevision).toBe(4);
  await expect(page.getByRole("radiogroup", { name: /texture/i })).toHaveCount(0);
  const central = page.locator(`main img[src="${candidatePicture}"]`).first();
  await expect(central).toBeVisible();
  expect((await central.boundingBox())!.width).toBeGreaterThan(360);
  expect(await inView(page.getByRole("button", { name: /run again/i }))).toBe(true);
  await expect(strip).toHaveCount(4);
  await noSideways();
  await shot("Main revision 4");

  // The accepted candidate is told apart from the selected one and from a plain one, in words too, and everything is still there after a refresh.
  await page.getByRole("navigation", { name: "Project sidebar" }).locator('a[href^="/integrations/"]').first().click();
  await expect(source).toBeVisible();
  await candidates.last().click();
  await expect(candidates.first()).toContainText(/main revision 4/i);
  await expect(candidates.nth(1)).not.toContainText(/revision 4/i);
  await expect(candidates.last()).not.toContainText(/revision 4/i);
  await expect(candidates.last()).toHaveAttribute("aria-pressed", "true");
  await expect(candidates.first()).toHaveAttribute("aria-pressed", "false");
  const [accepted, plain, chosen] = [await look(candidates.first()), await look(candidates.nth(1)), await look(candidates.last())];
  expect(accepted).not.toBe(plain);
  expect(chosen).not.toBe(plain);
  expect(accepted).not.toBe(chosen);
  await shot("accepted candidate");
  await page.reload();
  await expect(source).toBeVisible();
  await expect(candidates).toHaveCount(adapted);
  // Acceptance actions only: the toggle cards carry aria-pressed and their own words are not an action.
  await expect(page.locator("button:not([aria-pressed]):enabled", { hasText: /accept/i })).toHaveCount(0);
  // Integration has no link back to Main of its own, so Main is reached as an operator would, through the sidebar.
  await page.getByRole("navigation", { name: "Project sidebar" }).getByRole("link", { name: /next version/i }).click();
  await expect(page.getByRole("radiogroup", { name: /composition/i })).toBeVisible();
  expect(await latestRevision()).toBe(4);
  await expect(page.getByRole("radiogroup", { name: /texture/i })).toHaveCount(0);
  await expect(page.locator(`main img[src="${candidatePicture}"]`).first()).toBeVisible();
  expect(await inView(page.getByRole("button", { name: /run again/i }))).toBe(true);
  await expect(strip).toHaveCount(4);
  await noSideways();

  expect(requested.filter((url) => url.origin !== origin && url.protocol.startsWith("http"))).toEqual([]);
  expect(requested.filter((url) => url.pathname.startsWith("/api/"))).toEqual([]);
});
