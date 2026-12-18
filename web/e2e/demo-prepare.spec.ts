import { expect, test } from "./demo";

test.use({ viewport: { width: 1366, height: 768 } });

/*
 * Preparing a reusable workflow in the launched demo (#324), at a common laptop size. Authored with the slice design and first run by
 * the independent reviewer. The vocabulary is that of `web/src/demo/PrepareWorkflow.test.tsx`: roles Composition, Palette and Texture
 * as radio groups of local pictures, numeric grain and seed controls, a button naming the example description, the existing
 * "Workflow file" input and the "What this version will run" region. What only a browser can show is checked here: that the screen
 * fits and reads at laptop size, that the pictures actually decode and differ, and that nothing but the demo's own files is requested.
 */

const ROLES = ["Composition", "Palette", "Texture"] as const;

const grainStudy = (extra: string[]) =>
  JSON.stringify({
    nodes: [
      ...ROLES.map((title, index) => ({ id: index + 1, type: "LoadImage", title, inputs: [], outputs: [{ name: "IMAGE", type: "IMAGE", links: [] }] })),
      { id: 4, type: "FilmGrain", title: "Film grain", inputs: [], outputs: [], widgets_values: [0.2] },
      ...extra.map((type, index) => ({ id: 5 + index, type, title: type, inputs: [], outputs: [] })),
      { id: 9, type: "SaveImage", inputs: [], outputs: [] },
    ],
    links: [],
  });

test("the operator prepares the three-input draft from a message and from a file, and keeps their choices", async ({ page, demo }, info) => {
  const origin = new URL(demo.url).origin;
  const requested: URL[] = [];
  page.on("request", (request) => requested.push(new URL(request.url())));

  await page.goto(demo.url);
  await page.getByRole("textbox", { name: "Project title" }).fill("Harbor lights");
  await page.getByRole("button", { name: "Start project" }).click();

  const conversation = page.getByRole("complementary", { name: "Conversation" });
  const workspace = page.getByRole("main");
  await expect(conversation.getByRole("heading", { name: "Main" })).toBeVisible();
  await expect(page.getByText(/integration/i).filter({ visible: true })).toHaveCount(0);

  // The empty workspace offers its three ways in without scrolling, and the page itself never scrolls sideways.
  const example = page.getByRole("button", { name: /example/i });
  await expect(example).toBeVisible();
  await expect(page.getByLabel("Workflow file")).toBeAttached();
  await info.attach("empty Main", { body: await page.screenshot(), contentType: "image/png" });

  await example.click();
  await expect(page.getByRole("textbox", { name: "Message" })).not.toHaveValue("");
  await page.getByRole("button", { name: "Send" }).click();

  const groups = ROLES.map((role) => page.getByRole("radiogroup", { name: new RegExp(role, "i") }));
  for (const group of groups) await expect(group).toBeVisible();
  const grain = page.getByRole("spinbutton", { name: /grain/i }).or(page.getByRole("slider", { name: /grain/i }));
  await expect(grain).toBeVisible();
  await expect(page.getByRole("img", { name: /expected output/i })).toBeVisible();

  // Laptop layout: the workspace sits beside the conversation, the slots fit inside it, and the page does not scroll sideways.
  const [space, thread] = await Promise.all([workspace.boundingBox(), conversation.boundingBox()]);
  expect(space!.x + space!.width).toBeLessThanOrEqual(thread!.x + 1);
  for (const group of groups) {
    const box = (await group.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(space!.x - 1);
    expect(box.x + box.width).toBeLessThanOrEqual(space!.x + space!.width + 1);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await info.attach("draft before images", { body: await page.screenshot(), contentType: "image/png" });

  // Every local picture decodes, and within a slot the pictures differ.
  for (const group of groups) {
    const pictures = group.locator("img");
    expect(await pictures.count()).toBeGreaterThanOrEqual(2);
    const sources = await pictures.evaluateAll((all) => all.map((image) => (image as HTMLImageElement).src));
    expect(new Set(sources).size).toBe(sources.length);
    for (const widths of await pictures.evaluateAll((all) => all.map((image) => (image as HTMLImageElement).naturalWidth))) expect(widths).toBeGreaterThan(0);
  }

  // Supply each slot on its own, replace one, then set grain and seed.
  await groups[0]!.getByRole("radio").nth(0).check();
  await groups[1]!.getByRole("radio").nth(1).check();
  await groups[2]!.getByRole("radio").nth(0).check();
  await groups[0]!.getByRole("radio").nth(1).check();
  await expect(groups[1]!.getByRole("radio").nth(1)).toBeChecked();
  await grain.fill("0.4");
  const seedPolicy = page.getByRole("radiogroup", { name: /seed/i });
  if (await seedPolicy.count()) await seedPolicy.getByRole("radio", { name: /^(?!.*(random|draw))/i }).first().check();
  await page.getByRole("spinbutton", { name: /seed/i }).fill("0");

  const review = page.getByRole("region", { name: /will run/i });
  await expect(review).toContainText(/\b1 render\b/);
  await expect(review).toContainText(/seed\D{0,24}\b0\b/i);
  await expect(review).not.toContainText(/random/i);
  for (const role of ROLES) await expect(review).toContainText(new RegExp(role, "i"));
  await info.attach("draft ready", { body: await page.screenshot(), contentType: "image/png" });

  // Nothing was started, and the choices come back after a refresh.
  await expect(page.locator('a[href^="/results/"], a[href^="/main/revisions/"]')).toHaveCount(0);
  await page.reload();
  await expect(groups[0]!.getByRole("radio").nth(1)).toBeChecked();
  await expect(groups[1]!.getByRole("radio").nth(1)).toBeChecked();
  await expect(groups[2]!.getByRole("radio").nth(0)).toBeChecked();
  await expect(grain).toHaveValue("0.4");
  await expect(page.getByRole("spinbutton", { name: /seed/i })).toHaveValue("0");

  // A second project is prepared from a supplied file: a step the demo has no part for is reported apart from the image slots.
  await page.getByRole("navigation", { name: "Project sidebar" }).getByRole("button", { name: "All projects" }).click();
  await page.getByRole("textbox", { name: "Project title" }).fill("Fog studies");
  await page.getByRole("button", { name: "Start project" }).click();
  await page.getByLabel("Workflow file").setInputFiles({ name: "grain-study.json", mimeType: "application/json", buffer: Buffer.from(grainStudy(["ColorMatchPlus"])) });
  const importStep = page.getByRole("button", { name: /^(import|prepare|save version)/i });
  if (await importStep.count()) await importStep.first().click();
  for (const group of groups) await expect(group).toBeVisible();
  await expect(page.getByText(/ColorMatchPlus/).first()).toBeVisible();
  for (const group of groups) await expect(group).not.toContainText("ColorMatchPlus");
  await info.attach("missing resource", { body: await page.screenshot(), contentType: "image/png" });

  // The first project's choices were not disturbed, and the session reached nothing outside the demo.
  await page.getByRole("navigation", { name: "Project sidebar" }).getByRole("button", { name: "All projects" }).click();
  await page.getByRole("list", { name: "Projects" }).getByRole("button", { name: "Harbor lights" }).click();
  await expect(groups[0]!.getByRole("radio").nth(1)).toBeChecked();
  expect(requested.filter((url) => url.origin !== origin && url.protocol.startsWith("http"))).toEqual([]);
  expect(requested.filter((url) => url.pathname.startsWith("/api/"))).toEqual([]);
});

test("the populated example reads as everyday Main at laptop size", async ({ page, demo }, info) => {
  await page.goto(demo.url);
  await page.getByRole("list", { name: "Projects" }).getByRole("button", { name: "Rain study" }).click();
  const conversation = page.getByRole("complementary", { name: "Conversation" });
  await expect(conversation.getByRole("heading", { name: "Main" })).toBeVisible();
  await page.getByRole("navigation", { name: "Project sidebar" }).getByRole("link", { name: /^Main/ }).click();

  const lake = page.getByRole("main").getByRole("img", { name: "Output 1" });
  await expect(lake).toBeVisible();
  expect(await lake.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  // The picture is large enough to judge, and the screen shows no Integration, record counts or evaluation vocabulary until asked.
  expect((await lake.boundingBox())!.width).toBeGreaterThan(240);
  for (const words of [/integration/i, /records? of the/i, /evaluation version/i]) {
    await expect(page.getByText(words).filter({ visible: true })).toHaveCount(0);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await info.attach("Rain study Main", { body: await page.screenshot(), contentType: "image/png" });
});
