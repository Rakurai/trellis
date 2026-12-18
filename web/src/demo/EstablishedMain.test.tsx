import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  type User,
  approve,
  chooseImage,
  enabled,
  guardNetwork,
  latestRevision,
  launch,
  openDisclosures,
  openResult,
  outputPicture,
  prepare,
  recorded,
  refresh,
  results,
  sendExample,
  startProject,
} from "./operator";

/*
 * Directing, repeating and measuring on established Main in the demo (#330), as an operator sees it, once the first result has been
 * accepted as Main 1 (#327). Setup and vocabulary are those of `FirstResult.test.tsx` and `operator.tsx`. Approved wording the app
 * already uses: "Apply and run", "Run again", "Back to Main", the "Results", "Iteration", "Execution", "Assessment", "Identity"
 * and "Settings" regions, and a setting's "Requested ..., effective ..." words. New for this slice, and the only names it asks the
 * implementation to meet:
 *   - Main's working place, once Main has a revision, shows that revision's picture (an image with a name) and offers
 *     a button whose name contains "run again", a button whose name contains "red tint" that previews the tint without running
 *     anything, and a button whose name contains "remove" and "texture";
 *   - a button whose name contains "apply and run" is offered only while a change (a tint, another image or settings, or
 *     Texture's removal) waits to be applied, and not again once it has been;
 *   - after a directed change a region whose name contains "compar" holds the starting picture and the current one;
 *   - a result's page offers buttons whose names contain "measure", one for each separate measurement, each used once; every
 *     observation is a list item of the card's Assessment region;
 *   - demo only: a checkbox whose name contains "fail" and one containing "moved" make the next run fail, or let Main move
 *     while it runs; each applies to one run.
 * Where the pictures and their tint look right is for the browser scenario; no sentence of copy or component structure is fixed.
 */

guardNetwork();

/** A project whose first result is accepted as Main 1, the operator back on Main's working place. */
async function establish(user: User, seed = "0") {
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await prepare(user, [0, 0, 0], seed);
  const first = await approve(user);
  const picture = outputPicture(first);
  const [href] = results();
  await user.click(first.getAllByRole("button", { name: /accept/i })[0] as HTMLElement);
  await waitFor(() => expect(latestRevision()).toBe(1));
  await atMain(user);
  return { href: href as string, picture };
}

/** Back on Main's working place from wherever the operator is. */
async function atMain(user: User) {
  const back = screen.queryByRole("link", { name: /back to main/i });
  if (back) await user.click(back);
  await screen.findByRole("radiogroup", { name: /composition/i });
}

const shown = () => screen.queryAllByRole("img").map((image) => image.getAttribute("src") ?? "");

const only = (name: RegExp) => {
  const found = enabled(name);
  expect(found, `one enabled ${name}`).toHaveLength(1);
  return found[0] as HTMLElement;
};

/** Presses `button` and returns the address of the one result it added. */
async function run(user: User, button: HTMLElement) {
  const before = results();
  await user.click(button);
  await waitFor(() => expect(results()).toHaveLength(before.length + 1));
  return results().find((href) => !before.includes(href)) as string;
}

/** A result's identity, its picture and what it says of its seed, opened from Main's strip and left again. */
async function inspect(user: User, href: string) {
  const result = await openResult(user, href);
  const card = await result.findByRole("region", { name: "Iteration" });
  await openDisclosures(user, card);
  const seen = {
    identity: within(card).getByRole("region", { name: "Identity" }).textContent,
    seed: within(card).getByRole("listitem", { name: "seed" }).textContent ?? "",
    applied: within(card).getByRole("list", { name: "Applied" }).textContent ?? "",
    picture: outputPicture(result),
  };
  await atMain(user);
  return seen;
}

test("a red tint is tried first, then applied: one result, one revision, compared with its starting picture, kept through a refresh and a project switch", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { href: startHref, picture: start } = await establish(user);

  expect(shown()).toContain(start);
  expect(enabled(/apply and run/i)).toEqual([]);
  expect(enabled(/run again/i)).toHaveLength(1);

  await user.click(screen.getByRole("button", { name: /red tint/i }));
  expect(results()).toEqual([startHref]);
  expect(latestRevision()).toBe(1);

  const tintedHref = await run(user, only(/apply and run/i));
  expect(latestRevision()).toBe(2);
  expect(results()).toHaveLength(2);
  expect(enabled(/apply and run/i)).toEqual([]);

  const tinted = await inspect(user, tintedHref);
  expect(tinted.picture).not.toBe(start);
  expect(tinted.applied).toMatch(/tint/i);
  expect(shown()).toContain(tinted.picture);
  const compared = within(screen.getByRole("region", { name: /compar/i }));
  expect(compared.getAllByRole("img").map((image) => image.getAttribute("src")).sort()).toEqual([start, tinted.picture].sort());

  await user.click(screen.getAllByRole("link").find((link) => link.getAttribute("href") === "/main/revisions/2") as HTMLElement);
  const revision = within(await screen.findByRole("region", { name: /revision 2/i }));
  expect(revision.getByRole("img", { name: "Output 1" }).getAttribute("src")).toBe(tinted.picture);
  expect(revision.getByRole("link", { name: /source result/i }).getAttribute("href")).toBe(tintedHref);

  refresh(view);
  await screen.findByRole("region", { name: /revision 2/i });
  await atMain(user);
  expect(results()).toEqual([startHref, tintedHref]);
  expect(latestRevision()).toBe(2);
  expect(within(screen.getByRole("region", { name: /compar/i })).getAllByRole("img")).toHaveLength(2);

  await user.click(within(await screen.findByRole("navigation", { name: "Project sidebar" })).getByRole("button", { name: "All projects" }));
  await user.click(within(await screen.findByRole("list", { name: "Projects" })).getByRole("button", { name: "Rain study" }));
  await screen.findByRole("navigation", { name: "Project sidebar" });
  await user.click(within(screen.getByRole("navigation", { name: "Project sidebar" })).getByRole("button", { name: "All projects" }));
  await user.click(within(await screen.findByRole("list", { name: "Projects" })).getByRole("button", { name: "Harbor lights" }));
  await screen.findByRole("radiogroup", { name: /composition/i });
  expect(results()).toEqual([startHref, tintedHref]);
});

test("replacing Texture's image keeps the input under its filename with new bytes, while removing it takes the input out of Main", async () => {
  const user = userEvent.setup();
  launch();
  await establish(user);
  const [firstHref] = results();
  const before = await recorded(user, await openResult(user, firstHref as string), "Texture");
  await atMain(user);

  await chooseImage(user, "Texture", 1);
  const replacedHref = await run(user, only(/apply and run/i));
  const replaced = await recorded(user, await openResult(user, replacedHref), "Texture");
  expect(replaced.filename).toBe(before.filename);
  expect(replaced.identity).toHaveLength(1);
  expect(replaced.identity).not.toEqual(before.identity);
  await atMain(user);

  await user.click(screen.getByRole("button", { name: /remove.*texture|texture.*remove/i }));
  const removedHref = await run(user, only(/apply and run/i));
  const removed = (await openResult(user, removedHref)).getByRole("region", { name: "Iteration" });
  expect(within(removed).queryByRole("listitem", { name: "Texture" })).toBeNull();
  expect(within(removed).getByRole("listitem", { name: "Composition" })).toBeDefined();
  expect(within(removed).getByRole("listitem", { name: "Palette" })).toBeDefined();
  await atMain(user);
  expect(screen.queryByRole("radiogroup", { name: /texture/i })).toBeNull();
  expect(screen.getByRole("radiogroup", { name: /palette/i })).toBeDefined();
  expect(latestRevision()).toBe(3);
});

test("running again adds a distinct result and one revision each time, zero stays zero, a random draw shows its own seed, and a refresh adds nothing", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { href } = await establish(user, "0");

  const second = await run(user, only(/run again/i));
  const third = await run(user, only(/run again/i));
  expect(new Set([href, second, third]).size).toBe(3);
  expect(latestRevision()).toBe(3);

  const zeros = [await inspect(user, second), await inspect(user, third)];
  expect(new Set(zeros.map((each) => each.identity)).size).toBe(2);
  for (const each of zeros) {
    expect(each.seed).toMatch(/seed\W*0\b/i);
    expect(each.seed).not.toMatch(/requested/i);
  }

  const policy = screen.getByRole("radiogroup", { name: /seed/i });
  await user.click(within(policy).getByRole("radio", { name: /random|draw/i }));
  const drawn = await run(user, only(/apply and run/i));
  const again = await run(user, only(/run again/i));
  const draws = [await inspect(user, drawn), await inspect(user, again)];
  const effective = draws.map((each) => /requested\s+random.*effective\s+(\d+)/i.exec(each.seed)?.[1]);
  expect(effective.every((seed) => seed !== undefined)).toBe(true);
  expect(effective[0]).not.toBe(effective[1]);
  expect(latestRevision()).toBe(5);

  refresh(view);
  await screen.findByRole("radiogroup", { name: /composition/i });
  expect(results()).toHaveLength(5);
  expect(latestRevision()).toBe(5);
});

test("separate measurements on a result keep earlier observations and tell zero, unjudged and failed apart without rendering or moving Main", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { href, picture } = await establish(user);
  const result = await openResult(user, href);

  const observations = () => within(within(screen.getByRole("region", { name: "Iteration" })).getByRole("region", { name: "Assessment" })).queryAllByRole("listitem").map((item) => item.textContent ?? "");
  let earlier: string[] = [];
  for (let count = 1; count <= 3; count += 1) {
    const [request] = enabled(/measure/i);
    expect(request, `measurement ${count} on offer`).toBeDefined();
    await user.click(request as HTMLElement);
    await waitFor(() => expect(observations()).toHaveLength(count));
    for (const kept of earlier) expect(observations()).toContain(kept);
    earlier = observations();
  }

  const kindOf = (text: string) => (/unjudged/i.test(text) ? "unjudged" : /fail/i.test(text) ? "failed" : "scored");
  expect(observations().map(kindOf).sort()).toEqual(["failed", "scored", "unjudged"]);
  expect(observations().find((text) => kindOf(text) === "scored")).toMatch(/(^|[^\w.])0(\.0+)?([^\w.]|$)/);
  expect(outputPicture(result)).toBe(picture);
  expect(result.getByRole("region", { name: "Execution" })).toHaveTextContent(/succeeded/i);
  expect(results()).toEqual([href]);
  expect(latestRevision()).toBe(1);

  refresh(view);
  await waitFor(() => expect(observations()).toHaveLength(3));
  expect(results()).toEqual([href]);
});

test("a failed run and a run overtaken by another change to Main stay in the results without overwriting Main", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { href, picture } = await establish(user);

  await user.click(screen.getByRole("checkbox", { name: /fail/i }));
  const failedHref = await run(user, only(/run again/i));
  expect(latestRevision()).toBe(1);
  expect(shown()).toContain(picture);
  const failed = await openResult(user, failedHref);
  expect(failed.getByRole("region", { name: "Execution" })).toHaveTextContent(/failed/i);
  expect(failed.queryByRole("img", { name: /output/i })).toBeNull();
  await atMain(user);
  expect((screen.getByRole("checkbox", { name: /fail/i }) as HTMLInputElement).checked).toBe(false);

  await user.click(screen.getByRole("button", { name: /red tint/i }));
  await user.click(screen.getByRole("checkbox", { name: /moved/i }));
  const before = results();
  await user.click(only(/apply and run/i));
  await waitFor(() => expect(latestRevision()).toBe(2));
  const added = results().filter((each) => !before.includes(each));
  expect(added.length).toBeGreaterThanOrEqual(1);

  const pictures: string[] = [];
  for (const each of added) pictures.push((await inspect(user, each)).picture);
  await user.click(screen.getAllByRole("link").find((link) => link.getAttribute("href") === "/main/revisions/2") as HTMLElement);
  const main = within(await screen.findByRole("region", { name: /revision 2/i })).getByRole("img", { name: "Output 1" }).getAttribute("src");
  expect(pictures.some((each) => each !== main)).toBe(true);
  await atMain(user);
  expect(enabled(/apply and run/i)).toHaveLength(1);

  refresh(view);
  await screen.findByRole("radiogroup", { name: /composition/i });
  expect(results()).toEqual(expect.arrayContaining([href, failedHref, ...added]));
  expect(results()).toHaveLength(before.length + added.length);
  expect(latestRevision()).toBe(2);
});
