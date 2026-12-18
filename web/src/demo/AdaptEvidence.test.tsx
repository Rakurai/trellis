import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { acceptActions, adapted, approveWork, BOTH, branchFrom, card, finish, guardNetwork, launch, only, openingOf, openMainPlace, reachMain3, refresh, run, selected, type User } from "./operator";

/*
 * What an adaptation shows stays what it showed (#333 R4). Reviewing again on a moved Main, choosing another effect and approving fresh
 * work each start something new beside the earlier candidates, and never rewrite them: each keeps its picture, its parent and its
 * links, after a reload too, and none of them can be accepted.
 */

guardNetwork();

const integrationLink = () =>
  within(screen.getByRole("navigation", { name: "Project sidebar" }))
    .getAllByRole("link")
    .find((link) => (link.getAttribute("href") ?? "").startsWith("/integrations/")) as HTMLElement;

/** What a candidate card shows: its name, where it was adapted to and its picture, not whether it is selected. */
const shownBy = (cards: HTMLElement[]) => cards.map((each) => ({ text: (each.textContent ?? "").replace(/(Finished|Selected) · /, " · "), picture: each.querySelector("img")?.getAttribute("src") ?? "" }));

/** Selects the candidate and reads what its selected result and comparison show. */
async function inspect(user: User, candidate: HTMLElement) {
  await user.click(candidate);
  const panel = selected();
  return {
    picture: panel.getByRole("img", { name: "Output 1" }).getAttribute("src"),
    open: openingOf(),
    links: panel.getAllByRole("link").map((link) => `${link.textContent}→${link.getAttribute("href")}`),
    comparison: within(screen.getByRole("region", { name: /compar/i })).getAllByRole("img").map((image) => image.getAttribute("src")),
    refused: acceptActions().length === 0,
  };
}

test("earlier candidates stay as they were, and out of reach of acceptance, through reviewing again, choosing another effect, fresh approval and a reload", async () => {
  const user = userEvent.setup();
  const view = launch();
  const reached = await reachMain3(user);
  await branchFrom(user, reached.tintedHref);
  await approveWork(user);
  await finish();
  await user.click(card(/exploration results/i, BOTH));
  await user.click(selected().getByRole("button", { name: /adapt/i }));
  await screen.findByRole("region", { name: /adaptation/i });
  await approveWork(user);
  await finish();

  const first = adapted();
  expect(first.length).toBeGreaterThanOrEqual(3);
  const before = shownBy(first);
  const evidence: Awaited<ReturnType<typeof inspect>>[] = [];
  for (const each of first) evidence.push(await inspect(user, each));
  expect(evidence.every((each) => each.refused === false)).toBe(true);

  // Main moves on, and the review is brought up to date: the earlier candidates are untouched and no longer acceptable.
  await openMainPlace(user);
  await run(user, only(/run again/i));
  await user.click(integrationLink());
  await user.click(screen.getByRole("button", { name: /review again|fresh review/i }));
  expect(shownBy(adapted())).toEqual(before);

  // Another effect is chosen: the earlier candidates still show the effect they were made with.
  await user.click(within(screen.getByRole("region", { name: /^source/i })).getByRole("checkbox", { name: /rain/i }));
  expect(shownBy(adapted())).toEqual(before);

  // Fresh work is approved: new candidates arrive beside the earlier ones, which stay as they were.
  await approveWork(user);
  await finish();
  const all = adapted();
  expect(all).toHaveLength(first.length * 2);
  expect(shownBy(all.slice(0, first.length))).toEqual(before);
  const fresh = shownBy(all.slice(first.length));
  expect(fresh.map((each) => each.picture).filter((picture) => before.some((old) => old.picture === picture))).toEqual([]);

  const check = async () => {
    const earlier = adapted().slice(0, first.length);
    for (const [index, each] of earlier.entries()) {
      const again = await inspect(user, each);
      expect(again, "an earlier candidate's picture, parent, links and comparison").toEqual({ ...evidence[index], refused: true });
      expect(acceptActions()).toEqual([]);
    }
  };
  await check();

  // Only the fresh work offers acceptance.
  await user.click(adapted()[first.length] as HTMLElement);
  expect(acceptActions()).toHaveLength(1);

  refresh(view);
  await screen.findByRole("region", { name: /^source/i });
  expect(shownBy(adapted().slice(0, first.length))).toEqual(before);
  expect(shownBy(adapted().slice(first.length))).toEqual(fresh);
  await check();
});
