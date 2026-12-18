import { lstatSync, readFileSync, readdirSync, readlinkSync } from "node:fs";
import { join } from "node:path";
import { imageBytes, openThroughChooser, slotLabel } from "./recorded";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 1200 } });

/*
 * An earlier experiment shows each retained image of its own and explains the absent ones. The project is the
 * recorded-comparison scenario of `tests/recorded_support.py` with the damaged outputs laid out on exp-001: two replicas that
 * repeat node 9 and output indices 0 and 1, one file never written and one digest that is wrong. The later run holds a single
 * picture of its own, which nothing of the earlier experiment may borrow. The records come from the stand-in `clo`.
 */

type Entry = { content: string; mtimeMs: number; mode: number };

/** Every file, link and directory under the target, `.git` included, as bytes, modification time and mode. */
function snapshot(root: string): Map<string, Entry> {
  const entries = new Map<string, Entry>();
  const visit = (directory: string): void => {
    for (const name of readdirSync(directory).sort()) {
      const path = join(directory, name);
      const info = lstatSync(path);
      const key = path.slice(root.length);
      if (info.isSymbolicLink()) entries.set(key, { content: `link:${readlinkSync(path)}`, mtimeMs: 0, mode: info.mode });
      else if (info.isDirectory()) {
        entries.set(key, { content: "directory", mtimeMs: 0, mode: info.mode });
        visit(path);
      } else entries.set(key, { content: readFileSync(path).toString("base64"), mtimeMs: info.mtimeMs, mode: info.mode });
    }
  };
  visit(root);
  return entries;
}

test("an earlier experiment shows each retained image of its own, explains the absent ones and leaves the source untouched", async ({
  page,
  studio,
}, testInfo) => {
  const target = studio.recorded("lighthouse", { slots: "damaged" });
  const before = snapshot(target.path);

  await openThroughChooser(page, studio.url, target.path);

  const runs = page.getByRole("navigation", { name: "Project sidebar" }).getByRole("list", { name: "Runs" });
  await expect(runs.getByRole("link")).toHaveCount(2);

  // The later run's single image, read first so nothing of the earlier experiment can borrow it.
  await runs.getByRole("link", { name: target.later.branch, exact: true }).click();
  await page.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /exp-001/ }).click();
  const later = page.getByRole("main").getByRole("img", { name: "Output of exp-001" });
  await expect(later).toBeVisible();
  const laterSource = (await later.getAttribute("src"))!;
  const laterBytes = await imageBytes(page, laterSource);
  expect(laterBytes.equals(target.later.image)).toBe(true);

  // The earlier, non-latest run and its first experiment.
  const earlier = target.commits["exp-001"]!;
  await runs.getByRole("link", { name: target.branch, exact: true }).click();
  await page.getByRole("list", { name: "Experiments" }).getByRole("link", { name: /exp-001/ }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/[^/]+/experiments/${earlier}$`));
  const main = page.getByRole("main");
  await expect(main.getByText(earlier)).toBeVisible();
  const outputs = main.getByRole("list", { name: "Outputs" });
  await expect(outputs.getByRole("listitem")).toHaveCount(target.slots.length);

  const sources: string[] = [];
  for (const [position, slot] of target.slots.entries()) {
    const item = outputs.getByRole("listitem").nth(position);
    await expect(item).toContainText(slotLabel(slot));
    const image = item.getByRole("img");
    if (slot.kind === "good") {
      await expect(image).toHaveCount(1);
      await expect(image).toHaveAccessibleName(new RegExp(`^${slotLabel(slot)}`));
      await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBeGreaterThan(0);
      const source = (await image.getAttribute("src"))!;
      expect(await imageBytes(page, source)).toEqual(slot.image);
      sources.push(source);
    } else {
      await expect(image).toHaveCount(0);
      const words = ((await item.textContent()) ?? "").replace(slotLabel(slot), "").replace("scored", "").trim();
      expect(words.length).toBeGreaterThan(0);
    }
  }
  expect(new Set(sources).size).toBe(sources.length);
  expect(sources).not.toContain(laterSource);
  expect(sources).toHaveLength(target.slots.filter((slot) => slot.kind === "good").length);

  // The later run's image is nowhere on the earlier experiment.
  for (const source of sources) expect((await imageBytes(page, source)).equals(laterBytes)).toBe(false);

  await page.screenshot({ path: testInfo.outputPath("experiment.png") });

  await page.reload();
  await expect(page.getByRole("main").getByRole("list", { name: "Outputs" }).getByRole("listitem")).toHaveCount(target.slots.length);

  expect(snapshot(target.path)).toEqual(before);
});
